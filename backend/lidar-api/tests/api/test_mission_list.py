import sqlite3
from pathlib import Path

import bcrypt
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from src.api import mission_protection_utils
from src.api.sqlite import potree_metacloud_state as states

SCHEMA = Path(__file__).parents[2] / "persist_state.sql"
DETAILS = ("fp", "output_path", "error_message", "detailed_error_message", "metacloud_filename")


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = str(tmp_path / "test.db")
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA.read_text())
    for key in ("open", "locked"):
        conn.execute(
            "INSERT INTO potree_metacloud_state (mission_key, fp, output_path, last_checked, processing_status,"
            " error_message, detailed_error_message, metacloud_filename, name, date, extra_attributes)"
            " VALUES (?, 'fp', '/path', 1, 'success', 'err', 'long err', 'f.metacloud', ?, '2026-01-01', '{}')",
            (key, f"Mission {key}"),
        )
    password_hash = bcrypt.hashpw(b"right", bcrypt.gensalt(4)).decode()
    conn.execute("INSERT INTO mission_protection VALUES ('locked', ?, 1, 1, 1)", (password_hash,))
    conn.commit()
    conn.close()

    def connect():
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        return connection

    monkeypatch.setattr(states, "get_db_connection", connect)
    monkeypatch.setattr(mission_protection_utils, "get_db_connection", connect)
    app = FastAPI()
    app.include_router(states.public_router)
    return TestClient(app)


def test_list_shows_protected_missions_without_internal_fields(client):
    body = client.get("/potree_metacloud_state").json()
    rows = {row["mission_key"]: row for row in body["data"]}

    assert body["count"] == 2
    assert rows["locked"]["is_protected"] is True
    assert rows["locked"]["name"] == "Mission locked"
    assert rows["locked"]["extra_attributes"] == "{}"
    assert rows["locked"]["processing_status"] == "success"
    assert all(rows["locked"][field] is None for field in DETAILS)
    assert rows["open"]["is_protected"] is False
    assert all(rows["open"][field] is not None for field in DETAILS)


def test_list_ignores_a_password(client):
    rows = client.get("/potree_metacloud_state", headers={"X-Mission-Password": "right"}).json()["data"]
    assert next(row for row in rows if row["mission_key"] == "locked")["fp"] is None


def test_single_mission_gives_the_details_with_the_password(client):
    url = "/potree_metacloud_state/locked"
    assert client.get(url).status_code == 403
    assert client.get(url, headers={"X-Mission-Password": "wrong"}).status_code == 403
    assert client.get(url, headers={"X-Mission-Password": "right"}).json()["fp"] == "fp"
