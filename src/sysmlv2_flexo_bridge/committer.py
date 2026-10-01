"""HTTP committer: push textual SysML v2 models to a Flexo MMS server.

Converts a textual model to change-record JSON and commits it to a project
(created on demand) via the SysML v2 REST client. Requires the optional
HTTP dependencies from ``requirements.txt`` and a ``FLEXO_API_KEY`` (see
:mod:`~sysmlv2_flexo_bridge.config`).
"""

from __future__ import annotations
from typing import Optional, Dict
import os

from sysmlv2_client import SysMLV2Client
from .core import convert_sysml_string_textual_to_json
from .config import DEFAULT_FLEXO_URL, default_base_and_token, load_env_from_repo_root
from sysml_api.api_lib import (
    create_sysml_project,
    get_project_by_name,
    commit_to_project,
)

DEFAULT_PROJECT_NAME = "Flexo_SysIDE_TestProject"


# === Core Commit Function ===
def commit_sysml_to_flexo(
    sysml_output: str,
    project_name: str,
    api_key: Optional[str] = None,
    project_id: Optional[str] = None,
    flexo_url: Optional[str] = None,
    verbose: bool = True,
    delete_project_data: bool = False,
    replace_model: bool = False,
) -> Dict[str, object]:
    """Commit SysML v2 textual content to a Flexo MMS SysML v2 server project.

    Steps:
        1. Convert the SysML text to Flexo change-record JSON
           (:func:`~sysmlv2_flexo_bridge.serde.convert_sysml_string_textual_to_json`).
        2. Resolve the target project by ID or name, creating it when
           absent.
        3. Commit the change and return commit metadata.

    Args:
        sysml_output: SysML v2 textual model to commit.
        project_name: Target project name; used for lookup (and as the name
            of a newly created project) when `project_id` is not given.
        api_key: API key; defaults to the ``FLEXO_API_KEY`` environment
            variable. Used as the bearer token, gaining a ``Bearer ``
            prefix when it lacks one.
        project_id: Existing project ID; skips the lookup/creation by name.
        flexo_url: Server base URL; defaults to ``FLEXO_URL`` or the local
            default. Only consulted when `api_key` is overridden.
        verbose: Print diagnostic progress to stdout.
        delete_project_data: Ask the server to delete the project's
            existing data as part of the commit.
        replace_model: Ask the server to replace the whole model with this
            payload instead of merging the change.

    Returns:
        A dictionary with:
            - ``base_url``: server base URL used
            - ``project_id``: resolved or created project ID
            - ``commit_id``: ID of the new commit
            - ``created_project``: True when the project was created here
            - ``commit_response``: raw commit response object

    Raises:
        EnvironmentError: If no API key is available.
        RuntimeError: If client construction, text conversion, or the
            commit itself fails (the commit also fails when the server
            returns no commit ID).
    """
    api_key = api_key or os.getenv("FLEXO_API_KEY")
    if not api_key:
        raise EnvironmentError("Missing FLEXO_API_KEY environment variable or function argument.")

    if flexo_url is None and api_key == os.getenv("FLEXO_API_KEY"):
        base_url, bearer_token = default_base_and_token()
    else:
        flexo_url = flexo_url or os.getenv("FLEXO_URL", DEFAULT_FLEXO_URL)
        base_url = flexo_url.rstrip("/") + "/"
        bearer_token = api_key if api_key.lower().startswith("bearer ") else f"Bearer {api_key}"

    if verbose:
        print(f"[Flexo] Base URL: {base_url}")
        print(f"[Flexo] Target project: name='{project_name}', id={project_id}")
        print("[Flexo] Authentication token is configured.")

    # --- Build client ---
    try:
        client = SysMLV2Client(base_url=base_url, bearer_token=bearer_token)
        if verbose:
            print("[Flexo] SysMLV2Client initialized successfully.")
    except Exception as e:
        raise RuntimeError(f"Failed to initialize SysMLV2Client: {e}") from e

    # --- Convert SysML text to JSON ---
    try:
        change_payload_str, _ = convert_sysml_string_textual_to_json(sysml_output)
        if verbose:
            print("[Flexo] Converted SysML text to JSON payload.")
    except Exception as e:
        raise RuntimeError(f"SysML text conversion failed: {e}") from e

    # --- Resolve or create project ---
    created_project = False
    proj_id = project_id

    if not proj_id:
        project, found_id = get_project_by_name(client, project_name)
        if found_id:
            proj_id = found_id
            if verbose:
                print(f"[Flexo] Found existing project '{project_name}' -> id: {proj_id}")
        else:
            created_project_obj, created_id, initial_commit_id = create_sysml_project(client, project_name)
            proj_id = created_id
            created_project = True
            if verbose:
                print(f"[Flexo] Created new project '{project_name}' -> id: {proj_id}")
    else:
        if verbose:
            print(f"[Flexo] Using provided project ID: {proj_id}")

    # --- Commit the change ---
    try:
        commit_response, commit_id = commit_to_project(client, proj_id, change_payload_str, delete_project_data = delete_project_data, replace_model = replace_model)
        if verbose:
            print(f"[Flexo] Commit response: {commit_response}")
            print(f"[Flexo] Commit successful, ID: {commit_id}")
    except Exception as e:
        raise RuntimeError(f"Commit operation failed: {e}") from e

    if not commit_id:
        raise RuntimeError(f"Commit failed: {commit_response}")

    return {
        "base_url": base_url,
        "project_id": proj_id,
        "commit_id": commit_id,
        "created_project": created_project,
        "commit_response": commit_response,
    }
