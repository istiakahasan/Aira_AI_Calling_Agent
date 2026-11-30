"""File upload for the public chat. OFF by default (ENABLE_UPLOADS=1 turns it on): the agent never reads an uploaded file (it only gets a link in
the chat text), so an open upload was all risk and no use. When on, it is limited: allow-listed types whose first bytes must match, a size cap
(MAX_UPLOAD_MB, default 5), random file names, and downloads are always sent as attachments with nosniff, so a file can never run as a page."""
import os
import re
import uuid

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

router = APIRouter(prefix="/upload", tags=["upload"])
files_router = APIRouter(tags=["upload"])

UPLOAD_DIR = os.getenv("UPLOAD_DIR") or os.path.join(os.path.dirname(__file__), "..", "..", "uploads")
MAX_BYTES = int(float(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024)
# extension -> the bytes the file must start with (None = not checked, text-like formats are not allowed at all)
_ALLOWED = {
    ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG\r\n\x1a\n",), ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",), ".pdf": (b"%PDF-",), ".doc": (b"\xd0\xcf\x11\xe0",), ".docx": (b"PK\x03\x04",),
}
_NAME = re.compile(r"^[0-9a-f]{32}\.[a-z]{2,5}$")


@router.post("")
async def upload_file(request: Request, file: UploadFile = File(...)):
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(file.filename or "")[1].lower()
    magic = _ALLOWED.get(ext)
    if magic is None:
        raise HTTPException(415, "this file type is not allowed")
    name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(UPLOAD_DIR, name)
    size, head = 0, b""
    try:
        with open(path, "wb") as out:
            while True:
                chunk = await file.read(64 * 1024)
                if not chunk:
                    break
                if len(head) < 16:
                    head += chunk[:16 - len(head)]
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, f"the file is larger than {MAX_BYTES // (1024 * 1024)} MB")
                out.write(chunk)
        if size == 0 or not any(head.startswith(m) for m in magic):
            raise HTTPException(415, "the file content does not match its type")
    except HTTPException:
        if os.path.exists(path):
            os.remove(path)
        raise
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        raise HTTPException(500, "upload failed")
    return {"url": f"{str(request.base_url).rstrip('/')}/uploads/{name}", "filename": os.path.basename(file.filename or name)}


@files_router.get("/uploads/{name}")
def get_upload(name: str):
    if not _NAME.match(name) or os.path.splitext(name)[1] not in _ALLOWED:
        raise HTTPException(404, "not found")
    path = os.path.join(UPLOAD_DIR, name)
    if not os.path.isfile(path):
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="application/octet-stream", filename=name,
                        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'", "Cache-Control": "private, no-store"})
