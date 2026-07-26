"""Thin async wrapper around the Supabase Storage REST API.

Not tied to a database table, so it deliberately sits outside the
`app_nwms_<table>_service.py` naming convention. Authenticates with the service
role key, which bypasses RLS — storage paths are namespaced by tenant instead:
`{tenant_guid}/{job_guid}/{filename}`.
"""

import re
import uuid
from urllib.parse import quote

import httpx

from app.config import settings

DEFAULT_CONTENT_TYPE = "application/octet-stream"
_UNSAFE_FILENAME_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


class StorageError(Exception):
    """Raised when a Supabase Storage operation does not succeed."""


def safe_filename(filename: str) -> str:
    """Strips directory components and unsafe characters from an uploaded filename.

    Keeps the object path predictable — the tenant/job prefix is what provides
    isolation, so the filename only needs to be inert.
    """
    stem = filename.replace("\\", "/").split("/")[-1].strip()
    cleaned = _UNSAFE_FILENAME_CHARS.sub("_", stem).lstrip(".")
    return cleaned or "upload"


def build_object_path(tenant_guid: uuid.UUID, job_guid: uuid.UUID, filename: str) -> str:
    """Builds the canonical storage path for an uploaded import file."""
    return f"{tenant_guid}/{job_guid}/{safe_filename(filename)}"


class StorageService:
    def __init__(self, bucket: str | None = None, timeout: float = 60.0) -> None:
        self.bucket = bucket or settings.supabase_storage_bucket
        self.timeout = timeout
        self.base_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object"

    def _headers(self) -> dict[str, str]:
        key = settings.supabase_service_role_key
        return {"Authorization": f"Bearer {key}", "apikey": key}

    def _url(self, path: str) -> str:
        return f"{self.base_url}/{self.bucket}/{quote(path, safe='/')}"

    async def upload(
        self, path: str, content: bytes, content_type: str = DEFAULT_CONTENT_TYPE
    ) -> str:
        """Uploads bytes to `path`, overwriting any existing object. Returns the path."""
        headers = self._headers()
        headers["Content-Type"] = content_type
        headers["x-upsert"] = "true"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(self._url(path), content=content, headers=headers)
        except httpx.HTTPError as exc:
            raise StorageError(f"Storage upload failed for '{path}': {exc}") from exc

        if response.status_code >= 400:
            raise StorageError(
                f"Storage upload failed for '{path}' ({response.status_code}): {response.text}"
            )
        return path

    async def download(self, path: str) -> bytes:
        """Downloads the object at `path` and returns its raw bytes."""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(self._url(path), headers=self._headers())
        except httpx.HTTPError as exc:
            raise StorageError(f"Storage download failed for '{path}': {exc}") from exc

        if response.status_code >= 400:
            raise StorageError(
                f"Storage download failed for '{path}' ({response.status_code}): {response.text}"
            )
        return response.content

    async def delete(self, path: str) -> None:
        """Deletes the object at `path`. Missing objects are not an error."""
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.delete(self._url(path), headers=self._headers())
        except httpx.HTTPError as exc:
            raise StorageError(f"Storage delete failed for '{path}': {exc}") from exc

        if response.status_code == 404:
            return
        if response.status_code >= 400:
            raise StorageError(
                f"Storage delete failed for '{path}' ({response.status_code}): {response.text}"
            )
