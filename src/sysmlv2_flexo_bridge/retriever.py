"""HTTP retriever: pull a model snapshot from a Flexo MMS server as text.

Authenticates against a Flexo MMS SysML v2 server, locates a project by
name, fetches its latest commit's elements, and converts the snapshot to
textual SysML v2 form. Requires the optional HTTP dependencies from
``requirements.txt`` and a ``FLEXO_API_KEY`` (see
:mod:`~sysmlv2_flexo_bridge.config`).
"""

from __future__ import annotations
from typing import Optional

from sysmlv2_client import SysMLV2Client
from .core import convert_json_to_sysml_textual
from .config import DEFAULT_FLEXO_URL, default_base_and_token, load_env_from_repo_root
from sysml_api.api_lib import get_project_by_name, get_last_commit_from_project


DEFAULT_PROJECT_NAME = "Flexo_SysIDE_TestProject"


# === Main Model Retrieval ===
def retrieve_latest_sysml_full_model(
    project_name: str = DEFAULT_PROJECT_NAME,
    base_url: Optional[str] = None,
    bearer_token: Optional[str] = None,
    verbose: bool = True,
    minimize_qualifications: bool = False,
) -> tuple[tuple[str, object] | None, list[str]]:
    """Retrieve the latest full SysML v2 model snapshot for a given project.

    Steps:
        1. Resolve the project by name on the Flexo server.
        2. Identify its latest commit.
        3. Fetch all model elements and convert them to textual SysML via
           :func:`~sysmlv2_flexo_bridge.serde.convert_json_to_sysml_textual`.

    Args:
        project_name: Name of the project to query.
        base_url: Server base URL; when either this or `bearer_token` is
            omitted, both are resolved from the environment
            (``FLEXO_URL`` / ``FLEXO_API_KEY``).
        bearer_token: Bearer credential, including the ``Bearer `` prefix.
        verbose: If True, print diagnostic information to stdout.
        minimize_qualifications: Print references with their shortest
            resolving names instead of fully qualified ones (see
            :func:`~sysmlv2_flexo_bridge.serde.convert_json_to_sysml_textual`).

    Returns:
        ``((sysml_text, model), warnings)`` as produced by
        :func:`~sysmlv2_flexo_bridge.serde.convert_json_to_sysml_textual`:
        the recreated textual notation with its
        :class:`~sysmlv2_flexo_bridge.model_walk.JsonModel`, or ``None``
        with the failure described in `warnings`.

    Raises:
        EnvironmentError: If credentials must come from the environment and
            ``FLEXO_API_KEY`` is not set.
        RuntimeError: If the project cannot be found on the server.
    """
    if base_url is None or bearer_token is None:
        base_url, bearer_token = default_base_and_token()

    if verbose:
        print(f"[Flexo] Base URL: {base_url}")
        print(f"[Flexo] Resolving project: '{project_name}'")

    client = SysMLV2Client(base_url=base_url, bearer_token=bearer_token)

    # --- Project lookup ---
    project_obj, project_id = get_project_by_name(client, project_name)
    if not project_id:
        raise RuntimeError(f"Project '{project_name}' not found on server {base_url}")

    if verbose:
        print(f"[Flexo] Found project '{project_name}' with ID: {project_id}")

    # --- Latest commit lookup ---
    latest_commit_id = get_last_commit_from_project(client, project_obj)
    if verbose and latest_commit_id:
        print(f"[Flexo] Latest commit ID: {latest_commit_id}")

    # --- Model retrieval ---
    elements = client.list_elements(project_id, latest_commit_id)
    (sysml_text, model), warnings = convert_json_to_sysml_textual(
        elements, minimize_qualifications=minimize_qualifications
    )

    return (sysml_text, model), warnings
