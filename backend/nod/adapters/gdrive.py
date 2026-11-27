"""DrivePort over Drive v3 REST (httpx), same style as gcal.py. Scope drive.file: only files the
app created, so the Memory folder is found by an id kept in SQLite, never by a search by name.

No Docs API (it would have to be enabled in the Cloud project): a Doc is created and rewritten
as a text/plain upload (Drive converts it) and read as a text/plain export. Document text never
reaches a log line.
"""

import json
import logging
import uuid
from typing import Any

import httpx

from nod.adapters.ports import PortNotConnected
from nod.google_auth import GoogleTokens
from nod.phrases import t
from nod.settings import Settings

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3"
FOLDER = "application/vnd.google-apps.folder"
DOC = "application/vnd.google-apps.document"


class GoogleDrive:
    def __init__(self, settings: Settings, tokens: GoogleTokens) -> None:
        self._s, self._tokens = settings, tokens

    async def _call(
        self, method: str, url: str, headers: dict[str, str] | None = None, **kw: Any
    ) -> httpx.Response:
        """One retry on a network error, 5xx or an expired token. 404 goes back to the caller."""
        force = False
        for attempt in (1, 2):
            token = await self._tokens.access_token(force=force)  # PortNotConnected passes up
            auth = {"Authorization": f"Bearer {token}"}
            try:
                async with self._tokens.client() as c:
                    r = await c.request(method, url, headers=auth | (headers or {}), **kw)
            except httpx.TransportError as e:
                log.warning("google drive failed: %s", type(e).__name__)
                if attempt == 2:
                    raise
                continue
            if r.status_code == 401 and attempt == 1:
                force = True
                continue
            if r.status_code >= 500 and attempt == 1:
                continue
            if r.status_code in (401, 403):
                log.error("google drive refused: %s", r.status_code)
                raise PortNotConnected(t(self._s.ui_lang, "google_off"))
            if r.status_code != 404:
                r.raise_for_status()
            return r
        raise AssertionError("unreachable")  # pragma: no cover

    async def create_folder(self, name: str, parent: str | None = None) -> str:
        meta: dict[str, Any] = {"name": name, "mimeType": FOLDER}
        if parent:
            meta["parents"] = [parent]
        r = await self._call("POST", f"{API}/files", json=meta)
        return str(r.json()["id"])

    async def create_doc(self, name: str, parent: str, text: str) -> str:
        b = uuid.uuid4().hex
        meta = json.dumps({"name": name, "mimeType": DOC, "parents": [parent]})
        body = (
            f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{b}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{text}\r\n--{b}--"
        )
        r = await self._call(
            "POST", f"{UPLOAD}/files", params={"uploadType": "multipart"},
            content=body.encode(), headers={"Content-Type": f"multipart/related; boundary={b}"},
        )  # fmt: skip
        return str(r.json()["id"])

    async def is_alive(self, file_id: str) -> bool:
        r = await self._call("GET", f"{API}/files/{file_id}", params={"fields": "trashed"})
        return r.status_code == 200 and not r.json().get("trashed", False)

    async def list_docs(self, folder_id: str) -> list[tuple[str, str]]:
        q = f"'{folder_id}' in parents and mimeType='{DOC}' and trashed=false"
        r = await self._call(
            "GET", f"{API}/files", params={"q": q, "fields": "files(id,name)", "orderBy": "name"}
        )
        return [(str(f["id"]), str(f.get("name", ""))) for f in r.json().get("files", [])]

    async def find(self, name: str, parent: str, limit: int = 10) -> list[tuple[str, str, str]]:
        esc = name.replace("\\", "\\\\").replace("'", "\\'")  # the name is model output
        q = f"'{parent}' in parents and mimeType!='{FOLDER}' and trashed=false"  # our own id
        if name:
            q = f"name contains '{esc}' and " + q
        r = await self._call(
            "GET", f"{API}/files",
            params={
                "q": q, "fields": "files(id,name,webViewLink)", "orderBy": "modifiedTime desc",
                "pageSize": str(limit),
            },
        )  # fmt: skip
        return [
            (str(f["id"]), str(f.get("name", "")), str(f["webViewLink"]))
            for f in r.json().get("files", [])
            if f.get("webViewLink")
        ]

    async def upload_file(self, name: str, mime: str, data: bytes, parent: str) -> tuple[str, str]:
        b = uuid.uuid4().hex
        meta = json.dumps({"name": name, "parents": [parent]})
        head = f"--{b}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
        body = (
            head.encode()
            + f"--{b}\r\nContent-Type: {mime}\r\n\r\n".encode()
            + data
            + f"\r\n--{b}--".encode()
        )
        r = await self._call(
            "POST", f"{UPLOAD}/files",
            params={"uploadType": "multipart", "fields": "id,webViewLink"},
            content=body, headers={"Content-Type": f"multipart/related; boundary={b}"},
        )  # fmt: skip
        j = r.json()
        return str(j["id"]), str(j.get("webViewLink", ""))

    async def read_doc(self, doc_id: str) -> str:
        r = await self._call(
            "GET", f"{API}/files/{doc_id}/export", params={"mimeType": "text/plain"}
        )
        r.raise_for_status()  # 404: the user deleted it; the caller says memory is unavailable
        return r.text.lstrip("﻿")

    async def append_doc(self, doc_id: str, text: str) -> None:
        # ponytail: read + rewrite, last writer wins and the Doc's formatting is flattened;
        # Docs API batchUpdate (needs the API enabled) if that matters
        cur = (await self.read_doc(doc_id)).rstrip()
        await self.write_doc(doc_id, f"{cur}\n{text}\n")

    async def write_doc(self, doc_id: str, text: str) -> None:
        r = await self._call(
            "PATCH", f"{UPLOAD}/files/{doc_id}", params={"uploadType": "media"},
            content=text.encode(), headers={"Content-Type": "text/plain"},
        )  # fmt: skip
        r.raise_for_status()
