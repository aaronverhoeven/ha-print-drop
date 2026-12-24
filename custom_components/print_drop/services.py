"""The send_file action, for automations and scripts."""

from __future__ import annotations

from pathlib import Path
import shutil

import voluptuous as vol

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN
from .errors import PrintDropError
from .staging import Staging

_SCHEMA = vol.Schema(
    {
        vol.Required("config_entry_id"): cv.string,
        vol.Required("path"): cv.string,
        vol.Optional("start", default=False): cv.boolean,
        vol.Optional("plate", default=1): cv.positive_int,
        vol.Optional("plate_clear", default=False): cv.boolean,
        vol.Optional("overwrite", default=True): cv.boolean,
    }
)


def async_register_services(hass: HomeAssistant) -> None:
    """Register the action."""

    async def send_file(call: ServiceCall) -> ServiceResponse:
        staging: Staging = hass.data[DOMAIN]
        entry = next(
            (
                entry
                for entry in hass.config_entries.async_loaded_entries(DOMAIN)
                if entry.entry_id == call.data["config_entry_id"]
            ),
            None,
        )
        if entry is None:
            raise ServiceValidationError("That printer isn't set up in Print Drop.")
        source = Path(call.data["path"])
        allowed = await hass.async_add_executor_job(
            hass.config.is_allowed_path, str(source)
        )
        if not allowed:
            raise ServiceValidationError(
                f"Home Assistant isn't allowed to read {source}. Use a file in the "
                "media folder or add its folder to allowlist_external_dirs."
            )
        file = None
        try:
            size = await hass.async_add_executor_job(lambda: source.stat().st_size)
            target = await staging.async_new_path(size)
            await hass.async_add_executor_job(shutil.copyfile, source, target)
            try:
                file = await staging.async_adopt(target, source.name)
            except PrintDropError:
                await hass.async_add_executor_job(target.unlink)
                raise
            job = await entry.runtime_data.async_begin(
                file,
                start=call.data["start"],
                plate=call.data["plate"],
                plate_clear=call.data["plate_clear"],
                overwrite=call.data["overwrite"],
            )
        except PrintDropError as err:
            raise HomeAssistantError(err.message) from err
        except OSError as err:
            raise HomeAssistantError(f"Could not read {source}.") from err
        finally:
            if file is not None:
                await staging.async_discard(file.id)
        if job.error:
            raise HomeAssistantError(job.error)
        return {"result": job.phase, "file": job.name}

    async_register_admin_service(
        hass,
        DOMAIN,
        "send_file",
        send_file,
        schema=_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
