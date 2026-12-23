import sqlite3

import pytest
from fastapi.testclient import TestClient

from src.main import internal_app, public_app

COLUMNS = """folder_key, mission_key, fp, output_path, size_kb, file_count, last_checked, last_processed,
    processing_time, processing_status, error_message, detailed_error_message"""


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE folder_state ({COLUMNS})")
    conn.execute("CREATE TABLE mission_protection (mission_key, password_hash)")
    for key in ("open/las", "open/raw", "other/las"):
        conn.execute("INSERT INTO folder_state (folder_key, mission_key) VALUES (?, ?)", (key, key.split("/")[0]))
    conn.commit()
    conn.close()
    monkeypatch.setenv("DATABASE_PATH", str(path))


@pytest.mark.parametrize("app", [public_app, internal_app])
def test_prefix_route_is_reachable(app):
    response = TestClient(app).get("/sqlite/folder_state/prefix/open")
    assert response.status_code == 200
    assert {row["folder_key"] for row in response.json()["data"]} == {"open/las", "open/raw"}


@pytest.mark.parametrize("app", [public_app, internal_app])
def test_folder_route_still_works(app):
    assert TestClient(app).get("/sqlite/folder_state/open/las").json()["folder_key"] == "open/las"


def test_query_ignores_sql_of_the_caller():
    response = TestClient(internal_app).get(
        "/sqlite/query/folder_state", params={"columns": "1 AS injected", "where": "1=0", "limit": 2}
    )
    assert response.json()["count"] == 3
    assert len(response.json()["data"]) == 2
    assert "folder_key" in response.json()["data"][0]
