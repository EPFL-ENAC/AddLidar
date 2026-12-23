"""Mission protection utilities and middleware."""

import sqlite3
import bcrypt
import logging
from typing import Dict, List, Optional
from fastapi import HTTPException, Header

from src.api.rate_limit import current_attempt
from src.config.settings import settings

logger = logging.getLogger(__name__)


def get_db_connection():
    """Get database connection"""
    try:
        import os

        db_path = os.getenv("DATABASE_PATH", settings.DATABASE_PATH)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error as e:
        logger.error(f"Database connection error: {e}")
        raise


def is_mission_protected(mission_key: str) -> bool:
    """Check if a mission is password protected.

    Fail-closed: if the protection store cannot be reached we must assume the
    mission IS protected — returning False on error would silently drop the
    password check for every mission during a database outage.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT mission_key FROM mission_protection WHERE mission_key = ?",
            (mission_key,),
        )
        result = cursor.fetchone()
        conn.close()
        return result is not None
    except Exception as e:
        logger.error(
            f"Error checking mission protection for {mission_key} — failing closed: {e}"
        )
        return True


def validate_mission_password(mission_key: str, password: str) -> bool:
    """Validate a password for a protected mission.

    Raise HTTP 429 if the client sent too many wrong passwords.
    """
    attempt = current_attempt.get()
    if attempt:
        attempt.start()
    is_valid = _is_password_valid(mission_key, password)
    if attempt and is_valid:
        attempt.accept()
    return is_valid


def _is_password_valid(mission_key: str, password: str) -> bool:
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT password_hash FROM mission_protection WHERE mission_key = ?",
            (mission_key,),
        )
        row = cursor.fetchone()
        conn.close()

        if not row:
            return False

        password_hash = row["password_hash"]
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception as e:
        logger.error(f"Error validating password for mission {mission_key}: {e}")
        return False


def filter_protected_missions(rows: List, password: Optional[str] = None) -> List[Dict]:
    """Filter out protected missions unless a valid password is provided.

    Shared by the public listing endpoints: rows for password-protected
    missions must never leak their metadata (paths, dates, error details)
    to callers that have not authenticated for that mission.
    """
    data = []
    is_visible: Dict[str, bool] = {}
    for row in rows:
        row_dict = dict(row)
        mission_key = row_dict.get("mission_key")

        # One check per mission: each password check is slow on purpose
        if mission_key and mission_key not in is_visible:
            is_visible[mission_key] = not is_mission_protected(mission_key) or bool(
                password and validate_mission_password(mission_key, password)
            )
        if not mission_key or is_visible[mission_key]:
            data.append(row_dict)
    return data


# What the public mission list shows of a protected mission
_PUBLIC_FIELDS = {
    "mission_key",
    "name",
    "date",
    "extra_attributes",
    "processing_status",
    "last_checked",
    "last_processed",
    "last_checked_time",
    "last_processed_time",
}


def redact_protected_missions(rows: List[Dict]) -> List[Dict]:
    """Keep each mission in the list, but empty the internal fields of protected ones.

    Everybody can see a protected mission, and only its downloads need the
    password. Each row gets `is_protected`, so that the page can show a lock.
    """
    data = []
    for row in rows:
        is_protected = is_mission_protected(row["mission_key"])
        if is_protected:
            row = {field: value if field in _PUBLIC_FIELDS else None for field, value in row.items()}
        data.append({**row, "is_protected": is_protected})
    return data


def check_mission_access(mission_key: str, password: Optional[str] = None) -> None:
    """Check if access to a mission is allowed, raise HTTPException if not"""
    if not mission_key:
        return

    if is_mission_protected(mission_key):
        if not password:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "Mission is password protected",
                    "mission_key": mission_key,
                    "protected": True,
                },
            )

        if not validate_mission_password(mission_key, password):
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "Invalid password for protected mission",
                    "mission_key": mission_key,
                    "protected": True,
                },
            )


def extract_mission_from_path(file_path: str) -> Optional[str]:
    """Extract mission key from a file path.
    Assumes path format: /data/MISSION_KEY/... or /LiDAR/MISSION_KEY/...
    """
    try:
        # Skip traversal/normalization segments so ".." can never be taken
        # as a mission key (which would bypass the protection check).
        parts = [p for p in file_path.strip("/").split("/") if p not in ("..", ".", "")]
        if len(parts) >= 2:
            # If path starts with 'data' or 'LiDAR', the mission is the next part
            if parts[0] in ["data", "LiDAR"]:
                return parts[1]
            # Otherwise, assume first part is the mission
            return parts[0]
        return None
    except Exception as e:
        logger.error(f"Error extracting mission from path {file_path}: {e}")
        return None
