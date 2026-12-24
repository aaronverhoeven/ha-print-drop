"""Receives files from the browser."""

from __future__ import annotations

from http import HTTPStatus

from aiohttp import ClientError, web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.exceptions import Unauthorized

from .const import DOMAIN, MEGABYTE
from .errors import PrintDropError
from .staging import Staging


class UploadView(HomeAssistantView):
    """Takes a sliced file as the raw request body and describes it."""

    url = "/api/print_drop/upload"
    name = "api:print_drop:upload"

    async def post(self, request: web.Request) -> web.Response:
        """Store and check a file. Streams, so large files don't fill the memory."""
        if not request["hass_user"].is_admin:
            raise Unauthorized
        staging: Staging = request.app[KEY_HASS].data[DOMAIN]
        try:
            file = await staging.async_receive(
                request.query.get("name", ""),
                request.content_length,
                request.content.iter_chunked(MEGABYTE),
            )
        except PrintDropError as err:
            return self.json(
                {"code": err.code, "message": err.message}, HTTPStatus.BAD_REQUEST
            )
        except ClientError, ConnectionError:
            return self.json(
                {"code": "incomplete", "message": "The upload was cut off. Try again."},
                HTTPStatus.BAD_REQUEST,
            )
        return self.json(file.as_dict())
