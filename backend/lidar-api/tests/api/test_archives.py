import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit

import bcrypt
import pytest
from fastapi.testclient import TestClient

from src.api import archives
from src.main import internal_app, public_app

OPEN = "/open/las.tar.gz"
SECRET = "/secret/été 1.tar.gz"


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE folder_state (mission_key, output_path)")
    conn.execute("CREATE TABLE mission_protection (mission_key, password_hash)")
    for archive in (OPEN, SECRET, "/secret/other.tar.gz"):
        conn.execute("INSERT INTO folder_state VALUES (?, ?)", (archive.split("/")[1], f"/zips{archive}"))
    conn.execute("INSERT INTO mission_protection VALUES ('secret', ?)", (bcrypt.hashpw(b"right", bcrypt.gensalt(4)).decode(),))
    conn.commit()
    conn.close()
    monkeypatch.setenv("DATABASE_PATH", str(path))


def ask_link(path, password=None):
    headers = {"X-Mission-Password": password} if password else {}
    return TestClient(public_app).post("/archive-link", json={"path": f"/zips{path}"}, headers=headers)


def access(url):
    """Status that nginx gets for this URL"""
    parts = urlsplit(url)
    headers = {"X-Archive-Path": unquote(parts.path).encode()}
    for name, values in parse_qs(parts.query).items():
        headers[f"X-Archive-{name}"] = values[0].encode()
    return TestClient(internal_app).get("/archive-access", headers=headers).status_code


def test_open_archive_needs_no_signature():
    assert ask_link(OPEN).json()["url"] == OPEN
    assert access(OPEN) == 204


def test_protected_archive_needs_a_signed_link():
    assert access(SECRET) == 403
    url = ask_link(SECRET, "right").json()["url"]
    assert access(url) == 204


@pytest.mark.parametrize("password", [None, "wrong"])
def test_no_link_without_the_password(password):
    assert ask_link(SECRET, password).status_code == 403


def test_signature_is_for_one_archive_only():
    query = urlsplit(ask_link(SECRET, "right").json()["url"]).query
    assert access(f"/secret/other.tar.gz?{query}") == 403


@pytest.mark.parametrize("query", ["expires=9999999999&signature=00", "expires=&signature=", "expires=x&signature=é"])
def test_wrong_signature(query):
    assert access(f"{SECRET}?{query}") == 403


def test_link_expires(monkeypatch):
    url = ask_link(SECRET, "right").json()["url"]
    monkeypatch.setattr(archives.time, "time", lambda now=archives.time.time(): now + 7 * 3600)
    assert access(url) == 403


@pytest.mark.parametrize("path", ["/SECRET/other.tar.gz", "/secret./other.tar.gz", "/open/../secret/other.tar.gz", "/.DS_Store", "/"])
def test_unknown_path_is_refused(path):
    assert access(path) == 403
    assert ask_link(path, "right").status_code == 404


def test_access_route_is_not_public():
    assert TestClient(public_app).get("/archive-access", headers={"X-Archive-Path": OPEN}).status_code == 404
