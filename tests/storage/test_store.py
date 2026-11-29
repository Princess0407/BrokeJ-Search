from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from cairn.storage.store import ContentStore, content_key


@pytest.fixture
def store(tmp_path: Path) -> ContentStore:
    return ContentStore(tmp_path / "store")


def test_same_bytes_same_key(store: ContentStore) -> None:
    k1 = store.put(b"hello")
    k2 = store.put(b"hello")
    assert k1 == k2


def test_different_bytes_different_key(store: ContentStore) -> None:
    k1 = store.put(b"hello")
    k2 = store.put(b"world")
    assert k1 != k2


def test_duplicate_write_idempotent(store: ContentStore) -> None:
    data = b"idempotent"
    k1 = store.put(data)
    k2 = store.put(data)
    assert k1 == k2
    assert store.get(k1) == data


def test_stored_content_retrieved(store: ContentStore) -> None:
    data = b"some bytes"
    key = store.put(data)
    assert store.get(key) == data


def test_key_matches_sha256(store: ContentStore) -> None:
    data = b"check"
    key = store.put(data)
    assert key == hashlib.sha256(data).hexdigest()


def test_content_key_function(store: ContentStore) -> None:
    data = b"fn"
    assert content_key(data) == hashlib.sha256(data).hexdigest()


def test_exists(store: ContentStore) -> None:
    data = b"present"
    assert not store.exists(hashlib.sha256(data).hexdigest())
    store.put(data)
    assert store.exists(hashlib.sha256(data).hexdigest())


def test_get_missing_raises_key_error(store: ContentStore) -> None:
    key = "a" * 64
    with pytest.raises(KeyError):
        store.get(key)


def test_corrupted_content_detected(store: ContentStore, tmp_path: Path) -> None:
    s = ContentStore(tmp_path / "corrupt")
    data = b"original"
    key = s.put(data)
    path = s.root / key
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="integrity"):
        s.get(key)


def test_path_traversal_rejected(store: ContentStore) -> None:
    with pytest.raises(ValueError):
        store.get("../etc/passwd" + "a" * 51)


def test_path_traversal_put_rejected(store: ContentStore) -> None:
    with pytest.raises(ValueError):
        store._path("../evil" + "a" * 58)


def test_symlink_attack_rejected(store: ContentStore, tmp_path: Path) -> None:
    s = ContentStore(tmp_path / "sym")
    data = b"legit"
    key = s.put(data)
    path = s.root / key
    path.unlink()
    path.symlink_to("/etc/passwd")
    with pytest.raises(PermissionError):
        s.get(key)


def test_restrictive_permissions(store: ContentStore, tmp_path: Path) -> None:

    s = ContentStore(tmp_path / "perms")
    key = s.put(b"test")
    path = s.root / key
    mode = path.stat().st_mode & 0o777
    assert mode == 0o600, f"Expected 0o600, got {oct(mode)}"
    dir_mode = s.root.stat().st_mode & 0o777
    assert dir_mode == 0o700, f"Expected 0o700, got {oct(dir_mode)}"


def test_interrupted_write_no_partial_object(store: ContentStore, tmp_path: Path) -> None:
    """A failed write must not leave a valid-looking file."""

    s = ContentStore(tmp_path / "atomic")
    data = b"atomic"
    key = hashlib.sha256(data).hexdigest()

    original_write = Path.write_bytes

    def failing_write(self: Path, data: bytes) -> int:
        original_write(self, data)
        raise OSError("simulated failure")

    import unittest.mock as mock

    with mock.patch.object(Path, "write_bytes", failing_write):
        with pytest.raises(OSError):
            s.put(data)

    assert not s.exists(key), "Partial object must not exist after failed write"
