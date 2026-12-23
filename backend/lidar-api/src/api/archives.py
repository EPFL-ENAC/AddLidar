"""Download of the mission archives.

The file server (nginx) asks the internal route before it sends an archive. For a
protected mission, the page first gets a signed link from the public route.
"""

import hashlib
import hmac
import secrets
import time
from typing import Dict, Optional
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel

from src.api.mission_protection_utils import check_mission_access, get_db_connection, is_mission_protected

public_router = APIRouter()
internal_router = APIRouter()

# folder_state.output_path starts with the folder where the scanner writes the archives
_ARCHIVE_ROOT = "/zips"

# Long enough to resume the download of a large archive
_LINK_LIFETIME = 6 * 3600  # seconds

# Made at each start: a restart makes the old links invalid, and there is no secret
# to store. It works because the backend is one process with both APIs.
_SIGNING_KEY = secrets.token_bytes(32)


class ArchiveLinkRequest(BaseModel):
    path: str


def _find_mission(path: str) -> Optional[str]:
    """Mission of an archive, or None if the database does not list exactly this path."""
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT mission_key FROM folder_state WHERE output_path = ?", (_ARCHIVE_ROOT + path,)
        ).fetchone()
    finally:
        conn.close()
    return row["mission_key"] if row else None


def _sign(path: str, expires: str) -> str:
    return hmac.new(_SIGNING_KEY, f"{expires}\n{path}".encode(), hashlib.sha256).hexdigest()


@public_router.post("/archive-link")
async def create_archive_link(
    payload: ArchiveLinkRequest,
    x_mission_password: Optional[str] = Header(None, description="Password for protected missions"),
) -> Dict[str, str]:
    """Give the link of an archive, relative to the file server"""
    path = "/" + payload.path.removeprefix(_ARCHIVE_ROOT).lstrip("/")
    mission_key = _find_mission(path)
    if not mission_key:
        raise HTTPException(status_code=404, detail="Archive not found")

    url = quote(path)
    if is_mission_protected(mission_key):
        check_mission_access(mission_key, x_mission_password)
        expires = str(int(time.time()) + _LINK_LIFETIME)
        url += "?" + urlencode({"expires": expires, "signature": _sign(path, expires)})
    return {"url": url}


@internal_router.get("/archive-access", status_code=204)
async def check_archive_access(
    x_archive_path: str = Header(),
    x_archive_expires: str = Header(""),
    x_archive_signature: str = Header(""),
) -> Response:
    """Answer 204 if nginx can send this file, and 403 if not"""
    try:
        # nginx sends the bytes of the path, and the header is read as latin-1
        path = x_archive_path.encode("latin-1").decode("utf-8")
    except UnicodeError:
        raise HTTPException(status_code=403)

    mission_key = _find_mission(path)
    if not mission_key:
        raise HTTPException(status_code=403)
    if is_mission_protected(mission_key):
        is_signed = hmac.compare_digest(_sign(path, x_archive_expires).encode(), x_archive_signature.encode())
        if not is_signed or int(x_archive_expires) < time.time():
            raise HTTPException(status_code=403)
    return Response(status_code=204)
