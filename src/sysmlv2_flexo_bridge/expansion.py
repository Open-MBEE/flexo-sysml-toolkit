"""Minimal → full interchange-JSON expansion.

flexo_syside expanded minimal JSON by deserializing it with its engine and
re-serializing with full options. The bridge uses the equivalent chain
through the sysmlv2 engine: JSON → textual notation → full JSON. Recoverable
partial models survive because the engine's Flexo-aware JSON lifting accepts
them.
"""

from __future__ import annotations

import json
from typing import Any

from .core_multi_namespace import (
    convert_json_to_sysml_textual_multi_namespace,
    get_root_namespace_names,
)
from .library_sync import safe_model_filename
from .serde import _convert_sources_to_json, _normalize_model_sources


def expand_minimal_json_to_full_json(minimal_json: Any) -> tuple[list[dict[str, Any]], str]:
    """Expand minimal (compact) interchange JSON into the full property form.

    Round-trips through textual notation via the sysmlv2 engine: the
    minimal JSON is converted to text (one document per root namespace),
    then re-serialized in full form. Root namespace names (source file
    names, in Flexo convention) are preserved. Recoverable partial models
    survive the trip.

    Args:
        minimal_json: Minimal-form interchange JSON as a dict (single
            element), list of elements/change-records, or JSON text.

    Returns:
        ``(change_payload, json_string)``: the full-form elements as Flexo
        change records, and the unwrapped full-form element array as
        indented JSON text — the same shape the
        ``convert_sysml_*_to_json`` entry points return.

    Raises:
        TypeError: If `minimal_json` is not a dict, list, or str.
        ValueError: If the input contains no root namespace.
        RuntimeError: If the textual notation cannot be recreated from the
            input (the engine's warnings are included in the message).
    """
    if isinstance(minimal_json, (dict, list)):
        json_in = minimal_json
    elif isinstance(minimal_json, str):
        json_in = json.loads(minimal_json)
    else:
        raise TypeError(
            f"minimal_json must be dict/list/str, got {type(minimal_json).__name__}"
        )

    root_namespace_names = get_root_namespace_names(json_in)

    documents, captured_warnings = convert_json_to_sysml_textual_multi_namespace(json_in)
    if not documents:
        raise RuntimeError(
            "Expansion failed: could not recreate textual notation from minimal JSON: "
            + "; ".join(captured_warnings)
        )

    sysml_models = [
        (f"doc{index:04d}_{safe_model_filename(root_name)}", sysml_text)
        for index, (root_name, sysml_text) in enumerate(documents)
    ]

    return _convert_sources_to_json(
        _normalize_model_sources(sysml_models),
        root_namespace_names,
        json_out_path=None,
        minimal=False,
    )


def expand_minimal_json_to_full_json_model(
    minimal_json: Any,
) -> tuple[list[dict[str, Any]], str]:
    """Expand minimal interchange JSON to full form (alias entry point).

    flexo_syside offered a second, direct model-resolution path here; with
    the engine the textual round-trip *is* the resolution path, so this is
    the same operation as :func:`expand_minimal_json_to_full_json` — see it
    for parameters, return shape, and raised errors.
    """
    return expand_minimal_json_to_full_json(minimal_json)
