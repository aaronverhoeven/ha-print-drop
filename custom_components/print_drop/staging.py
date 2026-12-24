"""Files waiting in Home Assistant until they are sent to a printer."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable
from dataclasses import dataclass, field
import logging
from pathlib import Path
import shutil
import time
from typing import Any
import uuid

from homeassistant.core import HomeAssistant

from .const import DOMAIN, MAX_UPLOAD_SIZE, MEGABYTE, MIN_FREE_SPACE, STAGED_TTL
from .errors import PrintDropError
from .project import Project, clean_filename, read_project

_LOGGER = logging.getLogger(__name__)


@dataclass
class StagedFile:
    """A checked, sliced file on Home Assistant's disk."""

    id: str
    path: Path
    name: str
    size: int
    project: Project
    # Set when the file came from a printer's card: (config entry id, path there).
    origin: tuple[str, str] | None = None
    created: float = field(default_factory=time.time)
    in_use: int = 0

    def as_dict(self) -> dict[str, Any]:
        """Describe the file for the page."""
        return {
            "id": self.id,
            "name": self.name,
            "size": self.size,
            "on_printer": self.origin[0] if self.origin else None,
            **self.project.as_dict(),
        }


class Staging:
    """Keeps files for a day, then deletes them."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the store."""
        self._hass = hass
        self._dir = Path(hass.config.cache_path(DOMAIN))
        self._files: dict[str, StagedFile] = {}

    async def async_setup(self) -> None:
        """Start empty: files from before a restart can't be reached any more."""

        def reset() -> None:
            shutil.rmtree(self._dir, ignore_errors=True)
            self._dir.mkdir(parents=True, exist_ok=True)

        await self._hass.async_add_executor_job(reset)

    def get(self, file_id: str) -> StagedFile:
        """Return a waiting file."""
        if file := self._files.get(file_id):
            return file
        raise PrintDropError("expired", "That file is gone. Choose it again.")

    async def async_discard(self, file_id: str) -> None:
        """Delete a waiting file, unless it is being sent."""
        file = self._files.get(file_id)
        if file is None or file.in_use:
            return
        del self._files[file_id]
        await self._hass.async_add_executor_job(_unlink, file.path)

    async def async_prune(self) -> None:
        """Delete files that nobody used for a day."""
        limit = time.time() - STAGED_TTL
        for file in list(self._files.values()):
            if file.created < limit:
                await self.async_discard(file.id)

    async def async_new_path(self, size: int) -> Path:
        """Return where to write a new file, once there is room for it."""
        await self.async_prune()
        if size > MAX_UPLOAD_SIZE:
            raise PrintDropError(
                "too_large", f"Files can be at most {MAX_UPLOAD_SIZE // MEGABYTE} MB."
            )

        def check() -> bool:
            self._dir.mkdir(parents=True, exist_ok=True)
            return shutil.disk_usage(self._dir).free - size > MIN_FREE_SPACE

        if not await self._hass.async_add_executor_job(check):
            raise PrintDropError(
                "disk_full", "Home Assistant doesn't have enough free disk space."
            )
        return self._dir / f"{uuid.uuid4().hex}.3mf"

    async def async_receive(
        self, name: str, size: int | None, chunks: AsyncIterable[bytes]
    ) -> StagedFile:
        """Write an upload to disk as it arrives, then check it."""
        path = await self.async_new_path(size or 0)
        received = 0
        try:
            handle = await self._hass.async_add_executor_job(path.open, "wb")
            try:
                async for chunk in chunks:
                    received += len(chunk)
                    if received > MAX_UPLOAD_SIZE:
                        raise PrintDropError(
                            "too_large",
                            f"Files can be at most {MAX_UPLOAD_SIZE // MEGABYTE} MB.",
                        )
                    await self._hass.async_add_executor_job(handle.write, chunk)
            finally:
                await self._hass.async_add_executor_job(handle.close)
            if size is not None and received != size:
                raise PrintDropError("incomplete", "The upload was cut off. Try again.")
            return await self.async_adopt(path, name)
        except OSError as err:
            await self._async_drop(path)
            raise PrintDropError(
                "disk_error", "Home Assistant couldn't save the file."
            ) from err
        except BaseException:
            await self._async_drop(path)
            raise

    async def async_adopt(
        self, path: Path, name: str, origin: tuple[str, str] | None = None
    ) -> StagedFile:
        """Check a file that is already in the staging folder and keep it."""

        def read() -> tuple[int, Project]:
            return path.stat().st_size, read_project(path)

        size, project = await self._hass.async_add_executor_job(read)
        file = StagedFile(
            uuid.uuid4().hex, path, clean_filename(name), size, project, origin
        )
        self._files[file.id] = file
        return file

    async def _async_drop(self, path: Path) -> None:
        # Shielded, so an upload that is cancelled halfway is cleaned up too.
        await asyncio.shield(self._hass.async_add_executor_job(_unlink, path))


def _unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError as err:
        _LOGGER.warning("Could not delete %s: %s", path, err)
