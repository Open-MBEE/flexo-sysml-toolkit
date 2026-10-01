"""SFD-1760 acceptance: N files -> commit payload -> retrieve -> split
reproduces the original file set, partial models included.

The offline test treats the change payload as what a Flexo server stores and
returns verbatim; the live test (env-gated) drives an actual
flexo-mms-sysmlv2 service through the committer/retriever.
"""
import json
import os

import pytest

from sysmlv2_flexo_bridge import (
    convert_json_to_sysml_textual_multi_namespace,
    convert_sysml_files_textual_to_json,
    convert_sysml_models_textual_to_json,
)

from conftest import fixture_path

MODEL_FILE_PATHS = [
    fixture_path("multi_namespace/FlashlightStarterModel.sysml"),
    fixture_path("multi_namespace/FlashlightContextClassExercise.sysml"),
    fixture_path("multi_namespace/GeneralConcepts.sysml"),
    fixture_path("PartialSensor.sysml"),
]


def _split(payload):
    documents, warnings = convert_json_to_sysml_textual_multi_namespace(payload)
    assert warnings == []
    return documents


def test_commit_payload_roundtrip_reproduces_file_set():
    payload, _ = convert_sysml_files_textual_to_json(MODEL_FILE_PATHS, minimal=False)
    documents = _split(payload)

    assert [name for name, _text in documents] == [
        os.path.basename(path) for path in MODEL_FILE_PATHS
    ]

    # The partial model's unresolved names survive the payload round-trip.
    partial_text = dict(documents)["PartialSensor.sysml"]
    assert "MissingLibrary" in partial_text
    assert ":> MissingBase" in partial_text
    assert "MissingScalar" in partial_text
    assert all("<unresolved>" not in text for _name, text in documents)


def test_commit_payload_roundtrip_is_a_fixpoint():
    """Splitting, re-committing, and re-splitting changes nothing."""
    payload, _ = convert_sysml_files_textual_to_json(MODEL_FILE_PATHS, minimal=False)
    documents = _split(payload)

    payload_again, _ = convert_sysml_models_textual_to_json(documents, minimal=False)
    assert _split(payload_again) == documents


def test_commit_payload_roundtrip_minimal_matches_full():
    full_payload, _ = convert_sysml_files_textual_to_json(MODEL_FILE_PATHS, minimal=False)
    min_payload, _ = convert_sysml_files_textual_to_json(MODEL_FILE_PATHS, minimal=True)
    assert _split(min_payload) == _split(full_payload)


@pytest.mark.skipif(
    not os.getenv("FLEXO_INTEGRATION_URL"),
    reason="set FLEXO_INTEGRATION_URL (and FLEXO_BEARER_TOKEN) to run against a live flexo-mms-sysmlv2",
)
def test_live_flexo_commit_retrieve_roundtrip():
    pytest.importorskip("sysmlv2_client")
    from sysmlv2_flexo_bridge.committer import commit_sysml_to_flexo
    from sysmlv2_flexo_bridge.retriever import retrieve_latest_sysml_full_model

    base_url = os.environ["FLEXO_INTEGRATION_URL"]
    token = os.getenv("FLEXO_BEARER_TOKEN")
    project = "sysmlv2_flexo_bridge_it"

    with open(fixture_path("PartialSensor.sysml"), encoding="utf-8") as f:
        original = f.read()

    commit_sysml_to_flexo(
        original,
        project,
        flexo_url=base_url,
        api_key=token,
        verbose=False,
        replace_model=True,
    )
    (text, _model), warnings = retrieve_latest_sysml_full_model(
        project_name=project, base_url=base_url, bearer_token=token, verbose=False
    )
    assert warnings == []
    assert "MissingLibrary" in text
    assert ":> MissingBase" in text
