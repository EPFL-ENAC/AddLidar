import pytest
from pathlib import Path
from pydantic import ValidationError
from src.api.models import PointCloudRequest


def mock_file_is_file(self):
    valid_paths = [
        "/data/0001_Mission_Root/TEST_GENERATED/all_grouped_high_veg_10th_point.las",
        "/data/test.las",
    ]
    path_str = str(self)
    return path_str in valid_paths or path_str.replace("\\", "/") in valid_paths


@pytest.fixture(autouse=True)
def setup_mock_path(mocker):
    """Setup mock for Path.is_file() method"""
    mocker.patch.object(Path, "is_file", mock_file_is_file)


def test_file_path_validator():
    """Test the file path validator with various inputs"""
    # Test valid absolute path
    absolute_path = Path(
        "/0001_Mission_Root/TEST_GENERATED/all_grouped_high_veg_10th_point.las"
    )
    valid_path = Path(
        "/data/0001_Mission_Root/TEST_GENERATED/all_grouped_high_veg_10th_point.las"
    )
    request = PointCloudRequest(file_path=absolute_path)
    assert request.file_path == valid_path


# --- Security regression tests (command injection → RCE). The validators are
# --- defense in depth behind the argv-passing fix in k8s_addlidarmanager.py.

RCE_PAYLOAD = (
    "$( [ -f /output/pwned.txt ] || { id > /output/pwned.txt 2>&1; hostname; }; true )"
)


def test_file_path_rejects_traversal():
    """'..' must be rejected: it also bypassed mission protection via
    extract_mission_from_path('/data/../other/file.laz')."""
    with pytest.raises(ValidationError):
        PointCloudRequest(file_path="/data/mission/../secret/file.laz")
    with pytest.raises(ValidationError):
        PointCloudRequest(file_path="/data/../../etc/passwd")
    # Legit paths still work
    ok = PointCloudRequest(file_path="/data/mission/file.laz")
    assert ok.file_path == Path("/data/mission/file.laz")


def test_crs_validator_is_anchored():
    """EPSG prefix check was bypassable ('EPSG:1$(id)'); now anchored."""
    # Valid: simple and compound codes used by the UI
    for crs in ("EPSG:4326", "EPSG:2056", "EPSG:2056+5728"):
        req = PointCloudRequest(file_path="/data/test.las", outcrs=crs, incrs=crs)
        assert req.outcrs == crs
    # Invalid: anything not exactly EPSG:<digits>[+<digits>]
    for bad in ("EPSG:4326 $(id)", "EPSG:1;rm -rf /", "EPSG:", "4326", "EPSG:2056+"):
        with pytest.raises(ValidationError):
            PointCloudRequest(file_path="/data/test.las", outcrs=bad)


def test_remove_attribute_charset():
    """Attribute names must be plain identifiers — no shell metacharacters."""
    req = PointCloudRequest(
        file_path="/data/test.las", remove_attribute=["classification", "intensity", "color"]
    )
    assert req.remove_attribute == ["classification", "intensity", "color"]
    for bad in (RCE_PAYLOAD, "a;id", "a|id", "a&id", "a`id`", "a b", "$(id)"):
        with pytest.raises(ValidationError):
            PointCloudRequest(file_path="/data/test.las", remove_attribute=[bad])


def test_exploit_payload_is_rejected_end_to_end():
    """The exact PoC request body must be rejected at the model layer."""
    with pytest.raises(ValidationError):
        PointCloudRequest(
            file_path="/data/demo/file.laz",
            remove_attribute=[RCE_PAYLOAD],
            format="lasv14",
        )


def test_to_cli_arguments_legit_paths_unchanged():
    """The fix must not alter how legitimate arguments are built."""
    req = PointCloudRequest(
        file_path="/data/0001_Mission_Root/TEST_GENERATED/all_grouped_high_veg_10th_point.las",
        remove_attribute=["classification"],
        format="lasv14",
        outcrs="EPSG:2056+5728",
        density=2.5,
    )
    args = req.to_cli_arguments()
    assert args[0] == (
        "/data/0001_Mission_Root/TEST_GENERATED/all_grouped_high_veg_10th_point.las"
    )
    assert args[1:3] == ["--remove_attribute", "classification"]
    assert "-f=lasv14" in args
    assert "--outcrs=EPSG:2056+5728" in args
    assert "-d=2.5" in args
