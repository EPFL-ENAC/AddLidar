"""Names from the storage are data: the jobs never run them, and a delete never leaves the archives.

Run from the folder scanner: uv run --with pytest pytest
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock
from urllib.parse import unquote

import pytest
import yaml

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from lib import scanner as scanner_module  # noqa: E402
from lib.kubernetes_utils import render_job  # noqa: E402

NAMES = [
    "M055_AV4_Lidar_CH_Blatten_250815",
    "with space",
    "élève & co",
    'a"; touch PWNED; echo "b',
    "$(touch PWNED)",
    "`touch PWNED`",
    "a|b",
    "$HOME",
    "it's",
]


def run_job(tmp_path, template, context, index):
    """Run both scripts of a job with bash. Return the URL of the first API call."""
    job = yaml.safe_load(render_job((ROOT / template).read_text(), context))
    pod = job["spec"]["template"]["spec"]
    scripts = [
        pod["initContainers"][0]["command"][2],
        pod["containers"][0]["args"][0],
    ]

    tools = tmp_path / "bin"
    tools.mkdir()
    (tmp_path / "data").mkdir()
    (tools / "curl").write_text(
        f'#!/bin/bash\nfor a in "$@"; do case "$a" in http*) echo "$a" >> "{tmp_path}/urls";; esac; done\n'
    )
    (tools / "work").write_text("#!/bin/bash\necho done\n")
    for tool in tools.iterdir():
        tool.chmod(0o755)

    for script in scripts:
        for old, new in [
            ("/usr/local/bin/archive_one_folder.sh", f"{tools}/work"),
            ("/entrypoint.sh", f"{tools}/work"),
            ("/lidar/", f"{tmp_path}/lidar/"),
            ("/data/", f"{tmp_path}/data/"),
            ("/tmp/", f"{tmp_path}/data/"),
        ]:
            script = script.replace(old, new)
        subprocess.run(
            ["bash", "-c", script],
            cwd=tmp_path,
            env={
                "PATH": f"{tools}:{os.environ['PATH']}",
                "HOME": "/",
                "JOB_COMPLETION_INDEX": str(index),
            },
            check=True,
            capture_output=True,
            timeout=20,
        )
    assert not list(tmp_path.rglob("PWNED"))
    return (tmp_path / "urls").read_text().splitlines()[0]


@pytest.mark.parametrize("name", NAMES)
def test_compression_job(tmp_path, name):
    (tmp_path / "lidar" / name / "las").mkdir(parents=True)
    (tmp_path / "lidar" / name / "las" / "a.las").touch()
    context = {
        "folders": [["first", "f0"], [f"{name}/las", "f1"]],
        "orig_dir": "/lidar",
    }
    url = run_job(tmp_path, "job-batch-compression.template.yaml", context, 1)
    assert (tmp_path / "data" / "input_path.txt").read_text() == f"{name}/las\n"
    assert (tmp_path / "data" / "folder_valid.txt").read_text() == "true\n"
    assert unquote(url).endswith(f"/sqlite/folder_state/{name}/las")


@pytest.mark.parametrize("name", NAMES)
def test_potree_job(tmp_path, name):
    (tmp_path / "lidar" / name).mkdir(parents=True)
    (tmp_path / "lidar" / name / "x.metacloud").touch()
    context = {
        "metacloud_files": [
            ["first", "/lidar/first/x", "f0"],
            [name, f"{tmp_path}/lidar/{name}/x.metacloud", "f1"],
        ]
    }
    url = run_job(tmp_path, "job-batch-potree-converter.template.yaml", context, 1)
    assert (tmp_path / "data" / "mission_key.txt").read_text() == f"{name}\n"
    assert (tmp_path / "data" / "file_valid.txt").read_text() == "true\n"
    assert unquote(url).endswith(f"/sqlite/potree_metacloud_state/{name}")


@pytest.fixture
def deleted(monkeypatch):
    """Record the deletions. These tests never delete a file."""
    paths = []
    fake_os = MagicMock(wraps=os, path=os.path, remove=paths.append)
    monkeypatch.setattr(scanner_module, "os", fake_os)
    monkeypatch.setattr(scanner_module, "shutil", MagicMock(rmtree=paths.append))
    return paths


@pytest.fixture
def scanner(tmp_path):
    for folder in (
        "lidar/kept",
        "zips/kept",
        "zips/gone",
        "zips/Potree/kept",
        "zips/Potree/gone",
        "zips-other/x",
    ):
        (tmp_path / folder).mkdir(parents=True)
    api = MagicMock()
    api.get_all_missions.return_value = {
        "data": [{"mission_key": "kept"}, {"mission_key": "gone"}]
    }
    return scanner_module.DirectoryScanner(
        api, str(tmp_path / "lidar"), str(tmp_path / "zips")
    )


def test_cleanup_deletes_only_the_missing_mission(scanner, deleted, tmp_path):
    assert scanner.cleanup_deleted_missions() == ["gone"]
    assert deleted == [str(tmp_path / "zips/Potree/gone"), str(tmp_path / "zips/gone")]


@pytest.mark.parametrize("exists", [True, False])
def test_cleanup_stops_if_the_storage_is_empty(scanner, deleted, tmp_path, exists):
    scanner.original_root = str(tmp_path / ("bin" if exists else "missing"))
    if exists:
        (tmp_path / "bin").mkdir()
    assert scanner.cleanup_deleted_missions() == []
    assert deleted == []
    scanner.api_client.delete_mission.assert_not_called()


@pytest.mark.parametrize(
    "name", ["", ".", "..", "../zips-other", "Potree", "Footprints", "kept/../kept"]
)
def test_delete_refuses_a_name_that_is_not_a_mission(scanner, deleted, name):
    scanner._delete_mission_files(name)
    assert deleted == []
