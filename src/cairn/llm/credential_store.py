"""Where LLM provider API keys actually live: the OS credential store, never
`config.toml`, SQLite, or logs. Hidden behind a small interface so tests (and
any environment without a usable OS keyring backend) can substitute an
in-memory fake rather than touching a real keychain."""

from __future__ import annotations

from typing import Protocol

_SERVICE = "cairn-llm-provider"


class CredentialStore(Protocol):
    def set(self, key: str, value: str) -> None: ...
    def get(self, key: str) -> str | None: ...
    def delete(self, key: str) -> None: ...


class SystemKeyringStore:
    """Backed by `keyring` — Keychain on macOS, Credential Manager on
    Windows, Secret Service/kwallet on Linux. The only implementation used
    outside tests."""

    def set(self, key: str, value: str) -> None:
        import keyring

        keyring.set_password(_SERVICE, key, value)

    def get(self, key: str) -> str | None:
        import keyring

        return keyring.get_password(_SERVICE, key)

    def delete(self, key: str) -> None:
        import keyring

        try:
            keyring.delete_password(_SERVICE, key)
        except keyring.errors.PasswordDeleteError:
            pass
