from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from src.api import pod_logs


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """A log folder with one log, next to files that must stay out of reach."""
    logs = tmp_path / "pod-logs"
    logs.mkdir()
    (logs / "job-1_20260101_120000.log").write_text("hello")
    (logs / "notes.txt").write_text("not a log")
    (tmp_path / "secret.log").write_text("secret")
    (logs / "link.log").symlink_to(tmp_path / "secret.log")
    monkeypatch.setattr(pod_logs, "LOG_STORAGE_PATH", str(logs))
    return logs


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(pod_logs.router)
    return TestClient(app)


def test_reads_an_existing_log(storage, client):
    response = client.get("/pod-logs/job-1_20260101_120000.log")
    assert response.status_code == 200
    assert response.text == "hello"


@pytest.mark.parametrize("name", ["..%2Fsecret.log", "%2E%2E%2Fsecret.log", "notes.txt", "link.log", "nope.log", "*.log"])
def test_refuses_everything_else(storage, client, name):
    assert client.get(f"/pod-logs/{name}").status_code == 404
    assert client.delete(f"/pod-logs/{name}").status_code == 404
    assert (storage.parent / "secret.log").read_text() == "secret"
    assert (storage / "notes.txt").exists()


def test_deletes_only_the_named_log(storage, client):
    (storage / "job-2_20260101_120000.log").write_text("other")
    assert client.delete("/pod-logs/job-1_20260101_120000.log").status_code == 200
    assert not (storage / "job-1_20260101_120000.log").exists()
    assert (storage / "job-2_20260101_120000.log").exists()
