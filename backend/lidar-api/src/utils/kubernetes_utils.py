"""Kubernetes utilities for namespace detection."""

## WARNING : IF YOU UPDATE THIS FILE UPDATE THE ONE IN SCANNER/LIB/KUBERNETES_UTILS.PY TOO ##
import json
import os
import logging
import subprocess
import sys
from typing import Optional, Tuple, List, Dict, Any
from datetime import datetime

try:
    from kubernetes import client, config, utils
except ImportError:
    print("Error: kubernetes module not found.")
    sys.exit(1)

logger = logging.getLogger(__name__)


def get_current_namespace() -> str:
    """Get the current Kubernetes namespace where the scanner is running."""
    try:
        if os.path.exists("/var/run/secrets/kubernetes.io/serviceaccount/namespace"):
            with open("/var/run/secrets/kubernetes.io/serviceaccount/namespace", "r") as f:
                namespace = f.read().strip()
                logger.info(f"Detected current namespace from service account: {namespace}")
                return namespace
    except Exception as e:
        logger.warning(f"Failed to read namespace from service account: {e}")

    try:
        result = subprocess.run(
            [
                "kubectl",
                "config",
                "view",
                "--minify",
                "--output",
                "jsonpath={..namespace}",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            namespace = result.stdout.strip()
            logger.info(f"Detected current namespace from kubectl context: {namespace}")
            return namespace
    except Exception as e:
        logger.warning(f"Failed to get namespace from kubectl: {e}")

    logger.warning("Could not detect namespace, using 'default'")
    return "default"


def _read_json_env(name: str, expected_type: type) -> Optional[Any]:
    """Read a JSON value from an environment variable.

    Return None when the variable is not set or is empty. Raise ValueError
    when the value is not valid JSON or does not have the expected type.
    """
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"{name} is not valid JSON: {e}") from e
    if not isinstance(value, expected_type):
        raise ValueError(f"{name} must be a JSON {expected_type.__name__}, got {type(value).__name__}")
    return value


def get_node_scheduling_config() -> Tuple[Optional[List[Dict]], Optional[Dict]]:
    """Get the node scheduling of the jobs from the environment.

    JOB_NODE_SELECTOR is a JSON object, for example {"rcpnas3": "available"}.
    JOB_TOLERATIONS is a JSON list of objects with the keys key, value,
    operator and effect. A variable that is not set gives None, and the
    jobs then get no node selector or no toleration.
    """
    tolerations = _read_json_env("JOB_TOLERATIONS", list)
    node_selector = _read_json_env("JOB_NODE_SELECTOR", dict)
    logger.info(f"Job node scheduling: node_selector={node_selector}, tolerations={tolerations}")
    return tolerations, node_selector


def get_resource_config_from_env() -> Dict[str, str]:
    """Read resource configuration from environment variables."""
    return {
        "compression_cpu_request": os.environ.get("COMPRESSION_CPU_REQUEST", "500m"),
        "compression_memory_request": os.environ.get("COMPRESSION_MEMORY_REQUEST", "1Gi"),
        "compression_cpu_limit": os.environ.get("COMPRESSION_CPU_LIMIT", "2"),
        "compression_memory_limit": os.environ.get("COMPRESSION_MEMORY_LIMIT", "4Gi"),
        "potree_cpu_request": os.environ.get("POTREE_CPU_REQUEST", "1"),
        "potree_memory_request": os.environ.get("POTREE_MEMORY_REQUEST", "2Gi"),
        "potree_cpu_limit": os.environ.get("POTREE_CPU_LIMIT", "4"),
        "potree_memory_limit": os.environ.get("POTREE_MEMORY_LIMIT", "8Gi"),
    }


def create_kubernetes_job(template_path: str, context: Dict[str, Any], export_only: bool = False) -> Optional[int]:
    """Create a Kubernetes job from a Jinja2 template."""
    try:
        # Import these modules only when needed
        try:
            import jinja2
            import yaml
        except ImportError as e:
            logger.error(f"Missing required modules for job template creation: {e}")
            return None

        if not os.path.exists(template_path):
            logger.error(f"Template file not found at {template_path}")
            return None

        with open(template_path, "r") as f:
            template_content = f.read()

        template = jinja2.Template(template_content)
        job_yaml = template.render(**context)

        if export_only:
            print(job_yaml)
            return 1

        job_dict = yaml.safe_load(job_yaml)
        result = utils.create_from_dict(client.ApiClient(), job_dict, True)
        job_name = job_dict["metadata"]["name"]
        logger.info(f"Created job '{job_name}'")
        logger.debug(f"Job creation result: {result}")
        return 1

    except Exception as e:
        logger.error(f"Failed to create Kubernetes job: {e}")
        return None
