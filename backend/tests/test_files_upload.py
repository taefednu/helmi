"""P6 «Add files»: upload through the phone page into Helmi Memory / Files. No network."""

import logging
from pathlib import Path
from typing import cast

import pytest

from nod.adapters.fake import FakeDrive
from tests.test_phone import PUBLIC
from tests.test_phone_pages import google_on, phone


# tz: F9-3
def test_uploaded_files_land_in_the_files_folder_and_are_listed(tmp_path: Path) -> None:
    google_on(tmp_path)
    with phone(tmp_path) as c:
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        assert c.get("/m/api/files").json() == []
        got = c.post(
            "/m/api/files",
            files=[("files", ("отчёт.pdf", b"%PDF one", "application/pdf")),
                   ("files", ("../../a b.txt", b"two", "text/plain"))],
        )  # fmt: skip
        assert got.status_code == 200
        assert [r["name"] for r in got.json()] == ["отчёт.pdf", "a b.txt"]  # a path is cut off
        folder = next(i for i, f in drive.files.items() if f["name"] == "Files")
        stored = [f for f in drive.files.values() if f["parent"] == folder]
        assert [f["bytes"] for f in stored] == [b"%PDF one", b"two"]
        assert stored[0]["mime"] == "application/pdf"
        listed = c.get("/m/api/files").json()
        assert [r["name"] for r in listed] == ["a b.txt", "отчёт.pdf"]  # newest first
        assert listed[0]["link"].startswith("https://")
        page = c.get("/m/memory").text
        assert 'type="file" multiple' in page and 'id="drop"' in page  # button and drop zone


def test_upload_over_the_cap_is_413_with_a_human_phrase_and_stores_nothing(
    tmp_path: Path,
) -> None:
    google_on(tmp_path)
    with phone(tmp_path, ui_lang="ru") as c:
        c.app.state.settings.upload_max_mb = 1  # type: ignore[attr-defined]
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        big = ("files", ("big.bin", b"x" * (1024 * 1024 + 1), "application/octet-stream"))
        r = c.post("/m/api/files", files=[big])
        assert r.status_code == 413 and r.json()["detail"] == "Слишком большой: лимит 1 МБ."
        r = c.post("/m/api/files", files=[big], headers={"content-length": "10"})  # a lie
        assert r.status_code != 200  # the real size is checked too
        assert not any(f["name"] == "big.bin" for f in drive.files.values())
        assert c.post("/m/api/files", data={"a": "b"}).status_code == 400  # no file at all


def test_upload_needs_the_session_and_a_same_origin_page(tmp_path: Path) -> None:
    google_on(tmp_path)
    one = {"files": ("a.txt", b"x", "text/plain")}
    with phone(tmp_path) as c:
        r = c.post("/m/api/files", files=one, headers={"origin": "https://evil.example"})
        assert r.status_code == 403
        drive = cast(FakeDrive, c.app.state.memory._drive)  # type: ignore[attr-defined]
        assert not any(f["name"] == "a.txt" for f in drive.files.values())
        assert c.post("/m/api/files", files=one, headers={"origin": PUBLIC}).status_code == 200
        c.cookies.clear()
        assert c.post("/m/api/files", files=one).status_code == 401
        assert c.get("/m/api/files").status_code == 401


def test_upload_logs_size_and_id_never_the_name_or_the_bytes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    google_on(tmp_path)
    caplog.set_level(logging.DEBUG)
    with phone(tmp_path) as c:
        c.post("/m/api/files", files={"files": ("secret-plan.txt", b"TOPSECRET", "text/plain")})
    assert "TOPSECRET" not in caplog.text and "secret-plan" not in caplog.text
    assert "9 bytes" in caplog.text
