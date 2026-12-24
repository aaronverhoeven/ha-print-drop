"""Errors that are safe to show to the user."""

from __future__ import annotations


class PrintDropError(Exception):
    """An expected failure, with a stable code for the page and a readable message."""

    def __init__(self, code: str, message: str) -> None:
        """Initialize the error."""
        super().__init__(message)
        self.code = code
        self.message = message


class CannotConnect(PrintDropError):
    """The printer could not be reached."""


class InvalidAuth(PrintDropError):
    """The printer refused the access code."""


class CertificateError(PrintDropError):
    """The device at this address did not prove it is the expected printer."""


class Cancelled(PrintDropError):
    """The user stopped the transfer."""

    def __init__(self) -> None:
        """Initialize the error."""
        super().__init__("cancelled", "Stopped before the file finished sending.")
