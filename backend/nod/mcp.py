"""MCP endpoint for the user's other AIs (Claude, ChatGPT, Cursor): they put files into Helmi
Memory / Files. Hand-written Streamable HTTP subset (initialize, ping, tools/list, tools/call;
JSON replies, no SSE): the official ``mcp`` SDK is not a dependency, and three methods are
smaller than that dependency. A personal key allows exactly two tools and nothing else; sending to
people stays in executor.py (INV-1). Only the sha256 of a key is stored. Neither keys nor file
contents reach a log line: only the key id and sizes.
"""

import base64
import binascii
import json
import logging
import secrets
import time
from collections import deque
from datetime import UTC, datetime
from typing import Any, cast

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from nod.adapters.ports import PortNotConnected
from nod.gateway import Hub
from nod.phone import _h, require_phone  # pyright: ignore[reportPrivateUsage]
from nod.phone_text import TEXT

log = logging.getLogger("nod.mcp")


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
RATE_PER_MIN = 30
# ponytail: per-process memory, one limit for all tools; Redis or per-tool limits if this grows
_calls: dict[str, deque[float]] = {}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "add_file",
        "description": "Put a file into the user's Helmi knowledge base (the Files folder).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "File name, e.g. report.pdf"},
                "content_base64": {"type": "string", "description": "File bytes, base64"},
                "mime": {"type": "string", "description": "MIME type, optional"},
            },
            "required": ["name", "content_base64"],
        },
    },
    {
        "name": "list_files",
        "description": "List the files in the user's Helmi knowledge base (newest first).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class KeyBody(BaseModel):
    label: str = Field("AI", max_length=40)


async def _auth(request: Request) -> tuple[Hub, str, str]:
    """(the key owner's hub, key id, label) of the Bearer key; 401 for a missing, unknown or
    revoked one. The key names the user (F25): a key never reaches another user's files."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        h = _h(token)
        users = request.app.state.users
        uid = await users.user_of_mcp_key(h)
        hub = None if uid is None else await users.hub(uid)
        if hub is not None:
            async with hub.db.execute(
                "SELECT id, label, hash FROM mcp_keys "
                "WHERE user_id=? AND hash = ? AND revoked_at IS NULL", (hub.db.uid, h)
            ) as cur:  # fmt: skip
                row = await cur.fetchone()
            # lookup by the hash of a random secret; the final check is constant-time
            if row is not None and secrets.compare_digest(row["hash"], h):
                await hub.db.execute(
                    "UPDATE mcp_keys SET last_used_at = ? WHERE user_id=? AND id = ?",
                    (_ts(hub.now()), hub.db.uid, row["id"]),
                )
                await hub.db.commit()
                return hub, row["id"], row["label"]
    raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


def _limited(key_id: str) -> bool:
    now = time.monotonic()
    q = _calls.setdefault(key_id, deque())
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= RATE_PER_MIN:
        return True
    q.append(now)
    return False


def _result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


async def _call(request: Request, key_id: str, name: str, args: dict[str, Any]) -> Any:
    """The tool result, or None for a name that is not one of the two tools."""
    hub: Hub = request.state.hub
    s = hub.settings
    t = TEXT[s.ui_lang]
    memory = hub.memory
    if memory is None:
        return _result(t["files_off"], True)
    if name not in ("add_file", "list_files"):
        return None
    try:
        if name == "list_files":
            rows = await memory.list_files()
            return _result("\n".join(f"{n}: {u}" for _, n, u in rows) or t["files_none"])
        cap = s.upload_max_mb * 1024 * 1024
        raw = args.get("content_base64")
        if not isinstance(raw, str) or len(raw) > cap * 4 // 3 + 4:
            return _result(t["files_big"].format(n=s.upload_max_mb), True)
        data = base64.b64decode(raw, validate=True)
        if len(data) > cap:
            return _result(t["files_big"].format(n=s.upload_max_mb), True)
        mime = args.get("mime")
        fname = str(args.get("name", "")).replace("\\", "/").rsplit("/", 1)[-1][:200] or "file"
        fid, link = await memory.add_file(
            fname, mime if isinstance(mime, str) else "application/octet-stream", data
        )
        log.info("mcp add_file by key %s: %s, %d bytes", key_id, fid, len(data))
        return _result(f"{fid}: {link}")
    except (binascii.Error, ValueError):
        return _result(t["mcp_bad"], True)
    except PortNotConnected:
        return _result(t["files_off"], True)
    except httpx.HTTPError:
        return _result(t["files_err"], True)


def _rpc(id_: Any, result: Any = None, error: tuple[int, str] | None = None) -> JSONResponse:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": id_}
    if error:
        body["error"] = {"code": error[0], "message": error[1]}
    else:
        body["result"] = result
    return JSONResponse(body)


def build_mcp_router() -> APIRouter:
    r = APIRouter()
    guarded = APIRouter(dependencies=[Depends(require_phone)])

    @r.post("/mcp")
    async def mcp(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        hub, key_id, _label = await _auth(request)
        request.state.hub = hub
        if _limited(key_id):
            return JSONResponse({"error": "rate limit"}, 429, headers={"Retry-After": "60"})
        # base64 of the biggest allowed file + room for the JSON envelope; read with a hard stop
        limit = hub.settings.upload_max_mb * 1024 * 1024 * 4 // 3 + 64 * 1024
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            return JSONResponse({"error": "too large"}, 413)
        chunks: list[bytes] = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return JSONResponse({"error": "too large"}, 413)
            chunks.append(chunk)
        try:
            body: Any = json.loads(b"".join(chunks))
        except ValueError:
            return _rpc(None, error=(-32700, "parse error"))
        if not isinstance(body, dict):
            return _rpc(None, error=(-32600, "invalid request"))
        msg = cast(dict[str, Any], body)
        id_, method = msg.get("id"), msg.get("method")
        raw: Any = msg.get("params")
        params = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
        if id_ is None:  # a notification (e.g. notifications/initialized): no reply
            return Response(status_code=202)
        if method == "initialize":
            asked = params.get("protocolVersion")
            return _rpc(id_, {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "helmi", "version": "1"},
            })  # fmt: skip
        if method == "ping":
            return _rpc(id_, {})
        if method == "tools/list":
            return _rpc(id_, {"tools": TOOLS})
        if method == "tools/call":
            args: Any = params.get("arguments")
            out = await _call(
                request,
                key_id,
                str(params.get("name")),
                cast(dict[str, Any], args) if isinstance(args, dict) else {},
            )
            if out is None:
                return _rpc(id_, error=(-32602, "unknown tool"))
            return _rpc(id_, out)
        return _rpc(id_, error=(-32601, "method not found"))

    @r.get("/mcp")
    async def mcp_get() -> Response:  # pyright: ignore[reportUnusedFunction]
        return Response(status_code=405, headers={"Allow": "POST"})  # no server-initiated stream

    @guarded.get("/m/api/mcp-keys")
    async def list_keys(request: Request) -> list[dict[str, Any]]:  # pyright: ignore[reportUnusedFunction]
        """Never the key itself: only what the phone list shows."""
        hub: Hub = request.state.hub
        async with hub.db.execute(
            "SELECT id, label, created_at, last_used_at FROM mcp_keys "
            "WHERE user_id=? AND revoked_at IS NULL ORDER BY created_at DESC",
            (hub.db.uid,),
        ) as cur:
            return [dict(row) for row in await cur.fetchall()]

    @guarded.post("/m/api/mcp-keys")
    async def create_key(body: KeyBody, request: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """The only moment the key is visible: the answer of this call."""
        hub: Hub = request.state.hub
        key = "hlm_" + secrets.token_urlsafe(32)
        kid = secrets.token_hex(4)
        await hub.db.execute(
            "INSERT INTO mcp_keys (user_id, id, hash, label, created_at) VALUES (?, ?, ?, ?, ?)",
            (hub.db.uid, kid, _h(key), body.label.strip() or "AI", _ts(hub.now())),
        )
        await hub.db.commit()
        log.info("mcp key %s created", kid)
        return {"id": kid, "key": key}

    @guarded.delete("/m/api/mcp-keys/{kid}", status_code=204)
    async def revoke_key(kid: str, request: Request) -> None:  # pyright: ignore[reportUnusedFunction]
        hub: Hub = request.state.hub
        cur = await hub.db.execute(
            "UPDATE mcp_keys SET revoked_at = ? WHERE user_id=? AND id = ? AND revoked_at IS NULL",
            (_ts(hub.now()), hub.db.uid, kid),
        )
        await hub.db.commit()
        if cur.rowcount != 1:
            raise HTTPException(404)
        log.info("mcp key %s revoked", kid)

    r.include_router(guarded)
    return r
