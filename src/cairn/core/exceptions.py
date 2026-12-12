class BrokeJError(Exception):
    code = "brokej_error"


class InvalidDocumentError(BrokeJError):
    code = "invalid_document"


class ConnectorError(BrokeJError):
    code = "connector_error"


class ConnectorSchemaError(ConnectorError):
    code = "connector_schema_error"


class GitHubRateLimitError(ConnectorError):
    code = "github_rate_limit"


class SourceBusyError(BrokeJError):
    code = "source_busy"


class NotFoundError(BrokeJError):
    code = "not_found"


class ConflictError(BrokeJError):
    code = "conflict"


class ProviderError(BrokeJError):
    """Base for all LLM-provider failures (network, auth, malformed output)."""

    code = "provider_error"


class ProviderAuthError(ProviderError):
    code = "provider_auth_error"


class ProviderRateLimitError(ProviderError):
    code = "provider_rate_limit"


class ProviderTimeoutError(ProviderError):
    code = "provider_timeout"


class ProviderOutputError(ProviderError):
    """Provider returned a response that failed structured-output validation."""

    code = "provider_output_error"


class CircuitOpenError(ProviderError):
    code = "circuit_open"


class ConsentRequiredError(BrokeJError):
    code = "consent_required"


class LocalityError(BrokeJError):
    """Raised when a local-mode endpoint resolves to neither loopback nor
    RFC 1918, and the caller has not explicitly overridden the warning."""

    code = "locality_error"


class TelegramError(BrokeJError):
    """Raised for any Telegram Bot API failure: an invalid/revoked token, a
    network error, or an unexpected response shape. Never includes the bot
    token itself in the message."""

    code = "telegram_error"
