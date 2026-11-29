from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path
from typing import Any


class StorageKey(str):
    """Content-addressed storage key (sha256 hex digest)."""


def _reject_unsafe(key: str) -> None:
    if not key or "/" in key or "\\" in key or key.startswith(".") or len(key) != 64:
        raise ValueError(f"Unsafe storage key: {key!r}")
    if not all(c in "0123456789abcdef" for c in key):
        raise ValueError(f"Storage key is not a hex digest: {key!r}")


class ContentStore:
    """
    Content-addressed private file store.

    Objects are stored as <root>/<sha256_hex> with mode 0o600.
    Duplicate writes are idempotent; partial writes are atomic.
    Metadata (mime_type, original_filename) lives outside the key in the caller's DB.

    Compatibility note — existing source_documents records (P0–P2):
    ----------------------------------------------------------------
    ContentStore keys are bare 64-character lowercase hex SHA-256 digests,
    e.g. "d2a84f...".

    Existing source_documents.storage_key values were written as
    "{sha256}.pdf" (digest + file-extension suffix), e.g. "d2a84f....pdf".
    ContentStore._reject_unsafe enforces exactly 64 hex characters, so
    existing keys are NOT valid ContentStore keys as-is.

    Existing records remain readable via:
        settings.source_storage / source_document.storage_key

    Before ContentStore can replace that read path, callers must strip the
    suffix: `storage_key.removesuffix(".pdf")` (or the appropriate
    mime_type-derived extension).  A backward-compatible resolver should be
    added to `cairn.storage` before the storage integration step in P3+.

    DO NOT migrate existing files or update storage_key rows until that
    resolver and a schema migration plan have been reviewed.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    # --- write ---

    def put(self, data: bytes, *, verify: bool = True) -> StorageKey:
        """Store content, return its storage key. Idempotent."""
        digest = hashlib.sha256(data).hexdigest()
        dest = self._path(digest)
        if dest.exists():
            if verify:
                self._verify_existing(dest, digest)
            return StorageKey(digest)
        # atomic write: write to temp, then rename
        tmp = dest.with_suffix(".tmp")
        try:
            tmp.write_bytes(data)
            tmp.chmod(0o600)
            tmp.rename(dest)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return StorageKey(digest)

    # --- read ---

    def get(self, key: str) -> bytes:
        """Retrieve content by key; raises KeyError if not found."""
        _reject_unsafe(key)
        path = self._path(key)
        if not path.exists():
            raise KeyError(key)
        # guard against symlink attacks
        if path.is_symlink():
            raise PermissionError(f"Refusing symlink at storage path: {path}")
        data = path.read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        if actual != key:
            raise ValueError(f"Content integrity failure for key {key}")
        return data

    # --- query ---

    def exists(self, key: str) -> bool:
        _reject_unsafe(key)
        p = self._path(key)
        return p.exists() and not p.is_symlink()

    # --- internal ---

    def _path(self, key: str) -> Path:
        _reject_unsafe(key)
        return self.root / key

    def _verify_existing(self, path: Path, expected: str) -> None:
        if path.is_symlink():
            raise PermissionError(f"Refusing symlink at storage path: {path}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Existing content integrity failure for key {expected}")


def content_key(data: bytes) -> StorageKey:
    """Return the content-addressed key for the given bytes without storing."""
    return StorageKey(hashlib.sha256(data).hexdigest())
