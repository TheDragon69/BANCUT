"""Resumable desktop copy. Each accepted chunk is covered by a SHA-256 manifest."""
import hashlib
import json
import re
import shutil
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

import anyio
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from . import asr, config, storage

router = APIRouter(prefix="/api/transfers")
CHUNK = 8 * 1024 * 1024
_busy = set()
_guard = threading.Lock()


class Transfer(BaseModel):
    filename: str = Field(max_length=512)
    size: int = Field(gt=0, le=2**53 - 1)
    title: str = Field(default="", max_length=160)
    language_hint: Literal["auto", "en", "ru"] = "auto"


@contextmanager
def session(token):
    folder = config.DATA_DIR / "transfers" / token
    if not re.fullmatch("[a-f0-9]{32}", token) or folder.resolve() != folder:
        raise HTTPException(404, "Invalid transfer.")
    with _guard:
        if token in _busy:
            raise HTTPException(409, "Transfer is busy.")
        _busy.add(token)
    try:
        try:
            state = json.loads((folder / "manifest.json").read_bytes())
        except FileNotFoundError as exc:
            raise HTTPException(404, "Transfer not found.") from exc
        yield folder, state
    except ClientDisconnect as exc:
        # The unacknowledged tail will be truncated on retry.
        raise HTTPException(499, "Transfer interrupted.") from exc
    except OSError as exc:
        raise HTTPException(507, "Unable to write the transfer. Check free space and retry.") from exc
    finally:
        with _guard:
            _busy.remove(token)


@router.post("", status_code=201)
def begin(spec: Transfer):
    if Path(spec.filename).suffix.lower() not in config.ALLOWED_VIDEO_EXT:
        raise HTTPException(422, "Unsupported video format.")
    if config.MAX_UPLOAD_BYTES and spec.size > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Video exceeds BANCUT_MAX_UPLOAD_MB.")
    token = uuid.uuid4().hex
    folder = config.DATA_DIR / "transfers" / token
    try:
        with storage.reserve([(config.DATA_DIR, spec.size)]):
            folder.mkdir(parents=True)
            data = dict(**spec.model_dump(), id=token, chunk_size=CHUNK, offset=0, hashes=[])
            asr.atomic_json(folder / "manifest.json", data)
            return data
    except OSError as exc:
        raise HTTPException(507, str(exc)) from exc


@router.get("/{token}")
def status(token: str):
    with session(token) as (_, state):
        return state


@router.delete("/{token}", status_code=204)
def discard(token: str):
    with session(token) as (folder, _):
        shutil.rmtree(folder)
    return Response(status_code=204)


@router.put("/{token}")
async def append(request: Request, token: str, offset: int, sha256: str):
    with session(token) as (folder, state):
        if offset != state["offset"] or offset >= state["size"]:
            raise HTTPException(409, "Unexpected transfer offset.")
        length = min(CHUNK, state["size"] - offset)
        digest = hashlib.sha256()
        path = folder / "video.part"
        with storage.reserve([(folder, length)]):
            async with await anyio.open_file(path, "a+b") as output:
                if await output.tell() < offset:
                    raise HTTPException(409, "Partial copy is missing. Restart the import.")
                await output.truncate(offset)
                received = 0
                async for block in request.stream():
                    received += len(block)
                    if received > length:
                        raise HTTPException(413, "Chunk too large.")
                    digest.update(block)
                    await output.write(block)
            if received != length or digest.hexdigest() != sha256:
                raise HTTPException(422, "Chunk integrity check failed.")
            state["offset"] += received
            state["hashes"].append(sha256)
            asr.atomic_json(folder / "manifest.json", state)
        return {"offset": state["offset"]}


async def verify(request, path, state):
    if state["offset"] != state["size"] or path.stat().st_size != state["size"]:
        raise HTTPException(409, "Incomplete copy.")
    digest = hashlib.sha256()
    async with await anyio.open_file(path, "rb") as stream:
        for expected in state["hashes"]:
            if await request.is_disconnected():
                raise HTTPException(409, "Verification interrupted.")
            block = await stream.read(CHUNK)
            if hashlib.sha256(block).hexdigest() != expected:
                raise HTTPException(422, "Final integrity check failed. Restart the import.")
            digest.update(block)
        if await stream.read(1):
            raise HTTPException(422, "Invalid transfer manifest.")
    return digest.hexdigest()
