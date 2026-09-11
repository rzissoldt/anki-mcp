"""Domain-level errors with stable machine-readable codes."""

from __future__ import annotations


class SprachAppError(Exception):
    """Base application error."""

    code: str = "SPRACHAPP_ERROR"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


class AnkiUnavailableError(SprachAppError):
    """Raised when the configured Anki provider cannot be reached."""

    code = "ANKI_UNAVAILABLE"


class AnkiProtocolError(SprachAppError):
    """Raised when AnkiConnect returns an unexpected response."""

    code = "ANKI_PROTOCOL_ERROR"


class AnkiConfigError(SprachAppError):
    """Raised for invalid Anki-related configuration."""

    code = "ANKI_CONFIG_ERROR"


class MappingError(SprachAppError):
    """Raised when a note cannot be mapped to vocabulary fields."""

    code = "MAPPING_ERROR"


class SubtlexImportError(SprachAppError):
    """Raised when a SUBTLEX source cannot be parsed or imported."""

    code = "SUBTLEX_IMPORT_ERROR"


class HownetUnavailableError(SprachAppError):
    """Raised when OpenHowNet or its local core resources are unavailable."""

    code = "HOWNET_UNAVAILABLE"


class HownetImportError(SprachAppError):
    """Raised when local OpenHowNet resources cannot be imported."""

    code = "HOWNET_IMPORT_ERROR"


class GrammarImportError(SprachAppError):
    """Raised when HSK grammar sources cannot be parsed or imported."""

    code = "GRAMMAR_IMPORT_ERROR"


class GrammarUnavailableError(SprachAppError):
    """Raised when no HSK grammar structures are available for sampling."""

    code = "GRAMMAR_UNAVAILABLE"
