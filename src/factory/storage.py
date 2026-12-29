"""Blob-like artifact storage: local filesystem for dev, Azure Blob (Entra-only) in the cloud."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from factory.canonical import sha256_hex


class ArtifactStore(Protocol):
    def put(self, container: str, path: str, data: bytes) -> str: ...

    def get(self, container: str, path: str) -> bytes: ...

    def exists(self, container: str, path: str) -> bool: ...

    def list(self, container: str, prefix: str = "") -> list[str]: ...


class LocalArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _p(self, container: str, path: str) -> Path:
        p = (self.root / container / path).resolve()
        if not str(p).startswith(str((self.root / container).resolve())):
            raise PermissionError("path escapes container")
        return p

    def put(self, container: str, path: str, data: bytes) -> str:
        p = self._p(container, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return sha256_hex(data)

    def get(self, container: str, path: str) -> bytes:
        return self._p(container, path).read_bytes()

    def exists(self, container: str, path: str) -> bool:
        return self._p(container, path).exists()

    def list(self, container: str, prefix: str = "") -> list[str]:
        base = self.root / container
        if not base.exists():
            return []
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file() and str(p.relative_to(base)).startswith(prefix))


class AzureBlobArtifactStore:
    def __init__(self, account_name: str, credential: Any) -> None:
        from azure.storage.blob import BlobServiceClient

        self._svc = BlobServiceClient(f"https://{account_name}.blob.core.windows.net", credential=credential)

    def put(self, container: str, path: str, data: bytes) -> str:
        self._svc.get_blob_client(container, path).upload_blob(data, overwrite=True)
        return sha256_hex(data)

    def get(self, container: str, path: str) -> bytes:
        return self._svc.get_blob_client(container, path).download_blob().readall()

    def exists(self, container: str, path: str) -> bool:
        return bool(self._svc.get_blob_client(container, path).exists())

    def list(self, container: str, prefix: str = "") -> list[str]:
        return sorted(b.name for b in self._svc.get_container_client(container).list_blobs(name_starts_with=prefix))
