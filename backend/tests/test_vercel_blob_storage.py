from __future__ import annotations

import inspect
import io
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import storage as storage_module
from app.services.storage import (
    StorageConfigurationError,
    StorageError,
    StorageObjectNotFound,
    VercelBlobStorageService,
    get_storage_service,
)


class FakeBlobNotFoundError(RuntimeError):
    pass


class StrictFakeBlobClient:
    """Offline fake whose signatures mirror vercel.blob.BlobClient 0.7.2."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.put_calls: list[dict[str, object]] = []
        self.get_calls: list[dict[str, object]] = []

    def put(
        self,
        path: str,
        body: object,
        *,
        access: str = "public",
        content_type: str | None = None,
        add_random_suffix: bool = False,
        overwrite: bool = False,
        cache_control_max_age: int | None = None,
        multipart: bool = False,
        on_upload_progress=None,
        token: str | None = None,
    ):
        del cache_control_max_age, on_upload_progress, token
        if not overwrite and path in self.objects:
            raise RuntimeError("already exists")
        payload = bytes(body)
        self.objects[path] = payload
        self.put_calls.append(
            {
                "path": path,
                "body": payload,
                "access": access,
                "content_type": content_type,
                "add_random_suffix": add_random_suffix,
                "overwrite": overwrite,
                "multipart": multipart,
            }
        )
        return SimpleNamespace(pathname=path, url=f"https://private.blob.invalid/{path}")

    def get(
        self,
        url_or_path: str,
        *,
        access: str = "public",
        timeout: float | None = None,
        use_cache: bool = True,
        if_none_match: str | None = None,
        token: str | None = None,
    ):
        del if_none_match, token
        self.get_calls.append(
            {
                "path": url_or_path,
                "access": access,
                "timeout": timeout,
                "use_cache": use_cache,
            }
        )
        if url_or_path not in self.objects:
            raise FakeBlobNotFoundError("not found")
        return SimpleNamespace(status_code=200, content=self.objects[url_or_path])

    def head(self, url_or_path: str, *, token: str | None = None):
        del token
        if url_or_path not in self.objects:
            raise FakeBlobNotFoundError("not found")
        return SimpleNamespace(pathname=url_or_path, size=len(self.objects[url_or_path]))

    def delete(self, url_or_path, *, token: str | None = None) -> None:
        del token
        self.objects.pop(url_or_path, None)

    def list_objects(
        self,
        *,
        limit: int | None = None,
        prefix: str | None = None,
        cursor: str | None = None,
        mode: str | None = None,
        token: str | None = None,
    ):
        del limit, cursor, mode, token
        blobs = [
            SimpleNamespace(pathname=key)
            for key in self.objects
            if prefix is None or key.startswith(prefix)
        ]
        return SimpleNamespace(blobs=blobs, cursor=None, has_more=False)


def make_storage(client: StrictFakeBlobClient | None = None) -> VercelBlobStorageService:
    return VercelBlobStorageService(
        client=client or StrictFakeBlobClient(),
        not_found_exceptions=(FakeBlobNotFoundError,),
    )


def test_official_sdk_072_exposes_the_pinned_sync_contract():
    from vercel.blob import BlobClient
    from vercel.blob.types import GetBlobResult

    assert version("vercel") == "0.7.2"
    get_parameters = inspect.signature(BlobClient.get).parameters
    put_parameters = inspect.signature(BlobClient.put).parameters
    assert {"access", "timeout", "use_cache", "if_none_match", "token"} <= set(get_parameters)
    assert {"access", "content_type", "add_random_suffix", "overwrite", "multipart"} <= set(
        put_parameters
    )
    assert all(hasattr(BlobClient, name) for name in ("get", "head", "delete", "list_objects"))
    assert "content" in GetBlobResult.__annotations__


def test_private_blob_round_trip_download_and_delete(tmp_path: Path):
    client = StrictFakeBlobClient()
    storage = make_storage(client)
    key = "cases/1/documents/2/private-evidence.txt"

    assert storage.put(key, io.BytesIO(b"private evidence"), "text/plain") == key
    assert client.put_calls == [
        {
            "path": key,
            "body": b"private evidence",
            "access": "private",
            "content_type": "text/plain",
            "add_random_suffix": False,
            "overwrite": True,
            "multipart": False,
        }
    ]
    assert storage.exists(key)
    with storage.open_stream(key) as stream:
        assert stream.read() == b"private evidence"
    assert client.get_calls[-1] == {
        "path": key,
        "access": "private",
        "timeout": 30.0,
        "use_cache": False,
    }

    downloaded = storage.download_to_temp(key, suffix=".txt")
    try:
        assert downloaded.read_bytes() == b"private evidence"
    finally:
        downloaded.unlink(missing_ok=True)

    assert storage.create_presigned_download_url(key) is None
    storage.delete(key)
    assert not storage.exists(key)
    storage.delete(key)


def test_missing_blob_is_normalized_and_failed_temp_is_removed(tmp_path: Path, monkeypatch):
    storage = make_storage()
    original_named_temporary_file = storage_module.tempfile.NamedTemporaryFile

    def temp_in_test_dir(*args, **kwargs):
        return original_named_temporary_file(*args, dir=tmp_path, **kwargs)

    monkeypatch.setattr(storage_module.tempfile, "NamedTemporaryFile", temp_in_test_dir)
    key = "cases/9/documents/9/missing.txt"
    assert not storage.exists(key)
    with pytest.raises(StorageObjectNotFound):
        storage.open_stream(key)
    with pytest.raises(StorageObjectNotFound):
        storage.download_to_temp(key, suffix=".txt")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "unsafe_key",
    [
        "../outside.txt",
        "cases/1/../../outside.txt",
        "/absolute.txt",
        "cases\\1\\outside.txt",
        "cases//1/file.txt",
        "cases/./file.txt",
        " cases/1/file.txt",
        "cases/1/file.txt\x00",
    ],
)
def test_private_blob_rejects_unsafe_keys_before_provider_call(unsafe_key: str):
    client = StrictFakeBlobClient()
    storage = make_storage(client)
    with pytest.raises(StorageError):
        storage.put(unsafe_key, io.BytesIO(b"nope"), "text/plain")
    assert client.put_calls == []


def test_blob_errors_are_provider_independent():
    class FailingClient(StrictFakeBlobClient):
        def head(self, url_or_path: str, *, token: str | None = None):
            del url_or_path, token
            raise RuntimeError("provider details")

    storage = make_storage(FailingClient())
    with pytest.raises(StorageError, match="Vercel Blob") as exc:
        storage.exists("cases/1/documents/1/file.txt")
    assert isinstance(exc.value.__cause__, RuntimeError)


def test_blob_provider_alias_and_managed_runtime_fail_closed(monkeypatch):
    sentinel = object()
    monkeypatch.setattr(storage_module, "VercelBlobStorageService", lambda: sentinel)
    monkeypatch.setenv("STORAGE_PROVIDER", "blob")
    assert get_storage_service() is sentinel

    monkeypatch.delenv("STORAGE_PROVIDER", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    with pytest.raises(StorageConfigurationError):
        get_storage_service()


def test_blob_provider_requires_token_without_injected_client(monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    with pytest.raises(StorageConfigurationError, match="BLOB_READ_WRITE_TOKEN"):
        VercelBlobStorageService()
