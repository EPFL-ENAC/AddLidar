import pytest

from src.utils.kubernetes_utils import get_node_scheduling_config


def test_no_variable_gives_no_scheduling(monkeypatch):
    monkeypatch.delenv("JOB_NODE_SELECTOR", raising=False)
    monkeypatch.delenv("JOB_TOLERATIONS", raising=False)

    assert get_node_scheduling_config() == (None, None)


def test_empty_variable_gives_no_scheduling(monkeypatch):
    monkeypatch.setenv("JOB_NODE_SELECTOR", "  ")
    monkeypatch.setenv("JOB_TOLERATIONS", "")

    assert get_node_scheduling_config() == (None, None)


def test_node_selector_and_tolerations_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("JOB_NODE_SELECTOR", '{"rcpnas3":"available"}')
    monkeypatch.setenv(
        "JOB_TOLERATIONS",
        '[{"key":"dedicated","value":"rcpHAAS","operator":"Equal","effect":"NoExecute"}]',
    )

    tolerations, node_selector = get_node_scheduling_config()

    assert node_selector == {"rcpnas3": "available"}
    assert tolerations == [
        {
            "key": "dedicated",
            "value": "rcpHAAS",
            "operator": "Equal",
            "effect": "NoExecute",
        }
    ]


def test_the_namespace_does_not_change_the_scheduling(monkeypatch):
    monkeypatch.delenv("JOB_NODE_SELECTOR", raising=False)
    monkeypatch.delenv("JOB_TOLERATIONS", raising=False)
    monkeypatch.setattr(
        "src.utils.kubernetes_utils.get_current_namespace",
        lambda: "epfl-eso-addlidar-prod",
    )

    assert get_node_scheduling_config() == (None, None)


def test_invalid_json_fails_with_the_name_of_the_variable(monkeypatch):
    monkeypatch.setenv("JOB_NODE_SELECTOR", "rcpnas3=available")

    with pytest.raises(ValueError, match="JOB_NODE_SELECTOR is not valid JSON"):
        get_node_scheduling_config()


def test_wrong_json_type_fails(monkeypatch):
    monkeypatch.setenv("JOB_NODE_SELECTOR", '["rcpnas3"]')

    with pytest.raises(ValueError, match="JOB_NODE_SELECTOR must be a JSON dict"):
        get_node_scheduling_config()
