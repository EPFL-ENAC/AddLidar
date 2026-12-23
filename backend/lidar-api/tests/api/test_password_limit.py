"""The limit of wrong mission passwords covers each public route."""

import sqlite3

import bcrypt
import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from src.api import rate_limit
from src.api.rate_limit import RateLimiter
from src.main import internal_app
from src.main import public_app as app

PASSWORD = "right"
GATEWAY = "10.233.64.5"
LOAD_BALANCER = "10.95.136.22"

# As uvicorn does it with FORWARDED_ALLOW_IPS in the cluster
public_app = ProxyHeadersMiddleware(app, trusted_hosts="10.233.64.0/18,10.95.136.0/22")


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    conn = sqlite3.connect(path)
    folder = "folder_key, mission_key, fp, output_path, size_kb, file_count, last_checked, last_processed, "
    state = "processing_time, processing_status, error_message, detailed_error_message"
    conn.execute(f"CREATE TABLE folder_state ({folder}{state})")
    conn.execute(
        f"CREATE TABLE potree_metacloud_state ({folder}{state}, metacloud_filename, name, date, extra_attributes)"
    )
    conn.execute("CREATE TABLE mission_protection (mission_key, password_hash, last_checked, created_at, updated_at)")
    for key in ("secret", "other"):
        conn.execute("INSERT INTO folder_state (folder_key, mission_key) VALUES (?, ?)", (f"{key}/las", key))
        conn.execute("INSERT INTO potree_metacloud_state (mission_key) VALUES (?)", (key,))
        password = PASSWORD if key == "secret" else "another"
        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode()
        conn.execute("INSERT INTO mission_protection VALUES (?, ?, 0, 0, 0)", (key, password_hash))
    conn.commit()
    conn.close()
    monkeypatch.setenv("DATABASE_PATH", str(path))
    monkeypatch.setattr(rate_limit, "password_limiter", RateLimiter(5, 60))


def headers(password=None, client="198.51.100.1"):
    result = {"X-Forwarded-For": f"{client},{LOAD_BALANCER}"}
    if password:
        result["X-Mission-Password"] = password
    return result


def get(path):
    return lambda api, password, client: api.get(path, headers=headers(password, client))


ROUTES = {
    "validate": lambda api, password, client: api.post(
        "/sqlite/mission_protection/secret/validate", json={"password": password}, headers=headers(client=client)
    ),
    "export": lambda api, password, client: api.post(
        "/start-job/", json={"file_path": "/data/secret/a.metacloud"}, headers=headers(password, client)
    ),
    "folders": get("/sqlite/mission_folders/secret"),
    "folder": get("/sqlite/folder_state/secret/las"),
    "list": get("/sqlite/folder_state"),
    "mission": get("/sqlite/potree_metacloud_state/secret"),
}


@pytest.mark.parametrize("route", ROUTES.values(), ids=ROUTES.keys())
def test_wrong_passwords_are_limited(route):
    api = TestClient(public_app, client=(GATEWAY, 1234))
    assert 429 not in [route(api, "wrong", "198.51.100.1").status_code for _ in range(5)]
    assert route(api, "wrong", "198.51.100.1").status_code == 429
    # The limit is for one client, not for everybody behind the load balancer
    assert route(api, "wrong", "198.51.100.2").status_code != 429


def test_limit_is_shared_by_the_routes():
    api = TestClient(public_app, client=(GATEWAY, 1234))
    codes = [route(api, "wrong", "198.51.100.1").status_code for route in ROUTES.values()]
    assert codes[-1] == 429


@pytest.mark.parametrize("name", ["validate", "folders", "folder", "list", "mission"])
def test_right_password_is_not_limited(name):
    api = TestClient(public_app, client=(GATEWAY, 1234))
    codes = {ROUTES[name](api, PASSWORD, "198.51.100.1").status_code for _ in range(12)}
    assert codes == {200}


def test_export_refuses_a_wrong_password():
    response = ROUTES["export"](TestClient(public_app, client=(GATEWAY, 1234)), "wrong", "198.51.100.1")
    assert response.status_code == 403
    assert response.json()["message"] == "Invalid password for protected mission"


def test_internal_api_has_no_limit():
    api = TestClient(internal_app)
    codes = {api.get("/sqlite/mission_folders/secret", headers=headers("wrong")).status_code for _ in range(8)}
    assert codes == {403}
