"""The jobs get their node selector and tolerations from the environment, on dev and on prod.

Run from the folder scanner: uv run --with pytest pytest
"""

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from lib import kubernetes_utils  # noqa: E402

TEMPLATES = [
    "job-batch-compression.template.yaml",
    "job-batch-potree-converter.template.yaml",
]


def pod_spec(template):
    tolerations, node_selector = kubernetes_utils.get_node_scheduling_config()
    context = {
        "folders": [["a", "f0"]],
        "metacloud_files": [["a", "/lidar/a/x", "f0"]],
        "tolerations": tolerations,
        "node_selector": node_selector,
    }
    job = kubernetes_utils.render_job((ROOT / template).read_text(), context)
    return yaml.safe_load(job)["spec"]["template"]["spec"]


@pytest.mark.parametrize("template", TEMPLATES)
def test_no_variable_gives_no_scheduling(monkeypatch, template):
    monkeypatch.delenv("JOB_NODE_SELECTOR", raising=False)
    monkeypatch.delenv("JOB_TOLERATIONS", raising=False)
    monkeypatch.setattr(
        kubernetes_utils, "get_current_namespace", lambda: "epfl-eso-addlidar-prod"
    )
    spec = pod_spec(template)
    assert "nodeSelector" not in spec
    assert "tolerations" not in spec


@pytest.mark.parametrize("template", TEMPLATES)
def test_values_stay_strings_in_the_job(monkeypatch, template):
    """Kubernetes refuses a node selector with a boolean or a number."""
    monkeypatch.setenv("JOB_NODE_SELECTOR", '{"large":"true","zone":"1"}')
    monkeypatch.setenv(
        "JOB_TOLERATIONS",
        '[{"key":"large","value":"true","operator":"Equal","effect":"NoSchedule"}]',
    )
    spec = pod_spec(template)
    assert spec["nodeSelector"] == {"large": "true", "zone": "1"}
    assert spec["tolerations"] == [
        {"key": "large", "value": "true", "operator": "Equal", "effect": "NoSchedule"}
    ]


@pytest.mark.parametrize("value", ["rcpnas3=available", '["rcpnas3"]'])
def test_a_wrong_value_stops_the_job(monkeypatch, value):
    monkeypatch.setenv("JOB_NODE_SELECTOR", value)
    with pytest.raises(ValueError, match="JOB_NODE_SELECTOR"):
        kubernetes_utils.get_node_scheduling_config()
