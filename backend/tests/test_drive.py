import json
from pathlib import Path

import httpx
import pytest

from nod.adapters.gdrive import DOC, FOLDER, GoogleDrive
from nod.adapters.ports import PortNotConnected
from nod.google_auth import GoogleTokens
from tests.test_google import ACCESS, REFRESH, Google, cfg, tokens_with_file


def drive(tmp_path: Path, google: Google, expires_at: float = 9e12) -> GoogleDrive:
    return GoogleDrive(cfg(tmp_path), tokens_with_file(tmp_path, google, expires_at))


async def test_create_folder_and_doc(tmp_path: Path) -> None:
    google = Google((200, {"id": "root"}), (200, {"id": "doc"}))
    d = drive(tmp_path, google)
    assert await d.create_folder("Helmi Memory") == "root"
    assert await d.create_doc("About me", "root", "Hello ✓") == "doc"
    first, second = google.requests
    assert json.loads(first.content) == {"name": "Helmi Memory", "mimeType": FOLDER}
    assert first.headers["authorization"] == f"Bearer {ACCESS}"
    assert "uploadType=multipart" in str(second.url)
    body = second.content.decode()
    assert DOC in body and '"parents": ["root"]' in body and "Hello ✓" in body


async def test_is_alive_false_for_404_and_trashed(tmp_path: Path) -> None:
    google = Google((404, {}), (200, {"trashed": True}), (200, {"trashed": False}))
    d = drive(tmp_path, google)
    assert [await d.is_alive("x") for _ in range(3)] == [False, False, True]


async def test_read_doc_exports_plain_text_and_list_docs_by_folder(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/export"):
            assert req.url.params["mimeType"] == "text/plain"
            return httpx.Response(200, text="﻿notes")
        files = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]
        return httpx.Response(200, json={"files": files})

    s = cfg(tmp_path)
    s.google_token_path.parent.mkdir(parents=True)
    s.google_token_path.write_text(
        json.dumps({"access_token": ACCESS, "refresh_token": REFRESH, "expires_at": 9e12})
    )
    d = GoogleDrive(s, GoogleTokens(s, httpx.MockTransport(handler)))
    assert await d.read_doc("a") == "notes"
    assert await d.list_docs("root") == [("a", "A"), ("b", "B")]


async def test_401_refreshes_and_retries(tmp_path: Path) -> None:
    google = Google(
        (401, {}),
        (200, {"access_token": "NEW", "expires_in": 3600}),
        (200, {"id": "root"}),
    )
    assert await drive(tmp_path, google).create_folder("x") == "root"
    assert google.requests[-1].headers["authorization"] == "Bearer NEW"


async def test_append_rewrites_with_old_text_first(tmp_path: Path) -> None:
    class G(Google):
        def __call__(self, req: httpx.Request) -> httpx.Response:
            self.requests.append(req)
            if req.method == "GET":
                return httpx.Response(200, text="old\n")
            return httpx.Response(200, json={})

    google = G()
    await drive(tmp_path, google).append_doc("d", "new fact")
    assert google.requests[1].method == "PATCH"
    assert google.requests[1].content == b"old\nnew fact\n"


async def test_find_searches_by_name_escapes_the_query_and_skips_folders(tmp_path: Path) -> None:
    google = Google(
        (
            200,
            {
                "files": [
                    {"id": "a", "name": "pitch.pdf", "webViewLink": "https://d/a"},
                    {"id": "b"},
                ]
            },
        ),
        (200, {"files": []}),
    )
    d = drive(tmp_path, google)
    found = await d.find("o'pitch", "r1")
    assert found == [("a", "pitch.pdf", "https://d/a")]  # a file without a link is skipped
    q = google.requests[0].url.params["q"]
    assert q.startswith("name contains 'o\\'pitch'") and f"mimeType!='{FOLDER}'" in q
    assert "trashed=false" in q and "'r1' in parents" in q  # only inside that folder
    await d.find("", "r1")  # empty name: the listing, no name clause
    assert google.requests[1].url.params["q"].startswith("'r1' in parents")


async def test_without_token_drive_says_google_not_connected(tmp_path: Path) -> None:
    for lang, phrase in (("ru", "Google не подключён"), ("en", "Google isn't connected")):
        s = cfg(tmp_path, NOD_LANG=lang)
        d = GoogleDrive(s, GoogleTokens(s, Google().transport))
        with pytest.raises(PortNotConnected, match=phrase):
            await d.create_folder("x")


async def test_upload_file_is_one_multipart_request_with_the_bytes_untouched(
    tmp_path: Path,
) -> None:
    google = Google((200, {"id": "u1", "webViewLink": "https://d/u1"}))
    data = b"%PDF-1.7\r\n\x00\xff binary"
    got = await drive(tmp_path, google).upload_file("отчёт.pdf", "application/pdf", data, "files1")
    assert got == ("u1", "https://d/u1")
    (req,) = google.requests
    assert "uploadType=multipart" in str(req.url) and "webViewLink" in str(req.url)
    body = req.content
    assert data in body and b"Content-Type: application/pdf" in body
    assert json.dumps({"name": "отчёт.pdf", "parents": ["files1"]}).encode() in body
    assert req.headers["content-type"].startswith("multipart/related; boundary=")
