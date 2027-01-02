"""Loopback HTTP boundary. Check credentials before reading any request body."""
import hmac
import secrets
import shutil
import tempfile

from fastapi.routing import APIRoute
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from . import config

MIB = 1024 * 1024
TRANSCRIPT_LIMIT = 20 * MIB
LOOPBACK = {"127.0.0.1", "::1"}


class UploadForm(MultiPartParser):
    """Bound each file while Starlette is still spooling multipart data."""

    def __init__(self, request):
        self.initial = request.scope["route"].path == "/api/projects"
        self.fields = set()
        self.until_space_check = 0
        super().__init__(request.headers, request.stream(), max_files=2 if self.initial else 1, max_fields=6)

    def on_headers_finished(self):
        super().on_headers_finished()
        part = self._current_part
        if part.file is None:
            return
        name = part.field_name
        if name in self.fields or name not in ({"file", "transcript"} if self.initial else {"file"}):
            raise MultiPartException("Unexpected file field.")
        self.fields.add(name)
        self.video = self.initial and name == "file"
        self.written = 0

    def on_part_data(self, data, start, end):
        if self._current_part.file is not None:
            limit = config.MAX_UPLOAD_BYTES if self.video else TRANSCRIPT_LIMIT
            self.written += end - start
            if limit and self.written > limit:
                raise HTTPException(413, "Video exceeds BANCUT_MAX_UPLOAD_MB." if self.video else "Transcript is too large.")
            self.until_space_check -= end - start
            if self.until_space_check <= 0:
                if shutil.disk_usage(tempfile.gettempdir()).free < 64 * MIB + end - start:
                    raise HTTPException(507, "Insufficient space for upload.")
                self.until_space_check = 16 * MIB
        super().on_part_data(data, start, end)


class UploadRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()
        if self.path not in {"/api/projects", "/api/projects/{project_id}/transcript"} or "POST" not in self.methods:
            return handle

        async def bounded_form(request):
            media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
            if media_type != "multipart/form-data":
                raise HTTPException(415, "Expected a multipart upload.")
            try:
                # FastAPI consumes and closes the cached FormData in its normal handler.
                request._form = await UploadForm(request).parse()
            except MultiPartException as exc:
                raise HTTPException(400, "Invalid multipart upload.") from exc
            return await handle(request)

        return bounded_form


class Session:
    def __init__(self, token=None):
        if token is not None and (len(token) < 32 or not token.isascii() or not token.isalnum()):
            raise ValueError("BANCUT_API_TOKEN requires at least 32 random ASCII letters or digits.")
        self.bearer = token or secrets.token_hex(32)
        self.cookie = secrets.token_hex(32)

    def headers(self):
        return {"Authorization": f"Bearer {self.bearer}"}


def _limit(path):
    if path == "/api/projects":
        return config.MAX_UPLOAD_BYTES + TRANSCRIPT_LIMIT + MIB if config.MAX_UPLOAD_BYTES else 0
    if path == "/api/projects/video":
        return config.MAX_UPLOAD_BYTES
    if path.endswith("/transcript"):
        return TRANSCRIPT_LIMIT + MIB
    if path.startswith("/api/transfers/"):
        return 8 * MIB
    return MIB


class LocalAccess:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        client = scope.get("client")
        server = scope.get("server")
        path = scope["path"]
        method = scope["method"]

        async def reject(status, message):
            await JSONResponse({"detail": message}, status, headers={"Cache-Control": "no-store"})(scope, receive, send)

        if not client or client[0] not in LOOPBACK or not server or len(headers.getlist("host")) != 1:
            return await reject(403, "Use the local studio.")
        suffix = "" if server[1] == 80 else f":{server[1]}"
        if host not in {name + suffix for name in ("127.0.0.1", "localhost", "[::1]")}:
            return await reject(403, "Invalid local host.")
        if (len(headers.getlist("origin")) > 1 or len(headers.getlist("sec-fetch-site")) > 1
                or any(origin != f"http://{host}" for origin in headers.getlist("origin"))
                or headers.get("sec-fetch-site", "none") not in {"none", "same-origin"}):
            return await reject(403, "Use the local studio.")

        async def secure_send(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "no-referrer"
                out["Cross-Origin-Resource-Policy"] = "same-origin"
                out["X-Frame-Options"] = "DENY"
                out["Content-Security-Policy"] = (
                    "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:"
                )
                if not path.startswith("/assets/"):
                    out["Cache-Control"] = "no-store"
            await send(message)

        if path == "/connect" and method == "GET":
            return await HTMLResponse("<!doctype html><title>BANCUT</title>")(scope, receive, secure_send)
        session = scope["app"].state.session
        is_bearer = hmac.compare_digest(headers.get("authorization", "").encode(),
                                        f"Bearer {session.bearer}".encode())
        key = f"bancut_{server[1]}"
        if path == "/api/session" and method == "POST":
            if not is_bearer:
                return await reject(401, "Session required.")
            response = Response(status_code=204)
            response.set_cookie(key, session.cookie, httponly=True, samesite="strict", path="/api")
            return await response(scope, receive, secure_send)
        static = method in {"GET", "HEAD"} and (path == "/" or path.startswith("/assets/"))
        if not static and not is_bearer:
            value = Request(scope).cookies.get(key, "")
            if not hmac.compare_digest(value.encode(), session.cookie.encode()):
                return await reject(401, "Session required.")
        limit = _limit(path.rstrip("/"))
        length = headers.get("content-length")
        if length and (not length.isascii() or not length.isdecimal() or len(length) > 20):
            return await reject(400, "Invalid request size.")
        detail = "Request too large. Check the transcript size and BANCUT_MAX_UPLOAD_MB."
        if limit and length and int(length) > limit:
            return await reject(413, detail)

        remaining = limit

        async def limited_receive():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if limit and remaining < 0:
                raise HTTPException(413, detail)
            return message

        await self.app(scope, limited_receive, secure_send)
