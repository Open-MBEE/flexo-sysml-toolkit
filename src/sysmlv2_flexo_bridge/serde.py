"""Textual ↔ interchange-JSON conversion over the sysmlv2 engine.

Mirrors flexo_syside_lib.serde. The upstream engine emitted only set
properties; the sysmlv2 engine emits the complete property set with null /
empty-list placeholders, so engine output is normalized by dropping those
keys (`_strip_absent_properties`) to preserve the wire shape Flexo consumers
expect — in particular, root namespaces are detected throughout the stack by
the *absence* of `owningRelationship`.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from . import _engine
from .payload import ELEMENT_TYPE_KEY, wrap_elements_as_payload


def make_root_namespace_first_legacy(json_str: str) -> str:
    """Reorder an interchange-JSON array so the newest root namespace is first.

    Legacy Flexo responses stamp each root namespace's ``qualifiedName``
    with a commit timestamp; this picks the root with the latest parseable
    ISO-8601 timestamp (an unstamped root wins outright) and moves it to the
    front. Empty-string property values are normalized to ``null`` along the
    way. Superseded by the multi-namespace path; kept for
    ``convert_json_to_sysml_textual(make_root_namespace_first=True)``.

    Args:
        json_str: JSON text of a top-level element array.

    Returns:
        JSON text of the reordered, ``""``→``null``-normalized array.

    Raises:
        ValueError: If the array contains no root namespace (a ``Namespace``
            element without ``owningRelationship``).
    """
    obj = json.loads(json_str)

    found_root_namespace = None
    timestamp = datetime.fromisoformat("1970-01-01T12:00:00+00:00")

    def empty_to_none_and_search(element: Any, index: int | None = None) -> Any:
        nonlocal found_root_namespace, timestamp

        if isinstance(element, dict):
            if (
                element.get(ELEMENT_TYPE_KEY) == "Namespace"
                and element.get("owningRelationship") is None
            ):
                current = element.get("qualifiedName", None)
                if current is None:
                    found_root_namespace = index
                else:
                    try:
                        current_dt = datetime.fromisoformat(current.replace("Z", "+00:00"))
                        if current_dt > timestamp:
                            timestamp = current_dt
                            found_root_namespace = index
                    except Exception:
                        if found_root_namespace is None:
                            found_root_namespace = index

            return {
                key: empty_to_none_and_search(value)
                for key, value in element.items()
            }

        if isinstance(element, list):
            return [empty_to_none_and_search(value, i) for i, value in enumerate(element)]

        if element == "":
            return None

        return element

    obj = [empty_to_none_and_search(element, i) for i, element in enumerate(obj)]

    if found_root_namespace is None:
        raise ValueError("No root namespace found")

    obj.insert(0, obj.pop(found_root_namespace))
    return json.dumps(obj)


def _strip_absent_properties(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop null / empty-list properties, matching flexo_syside's set-properties-only payloads."""
    return [
        {key: value for key, value in element.items() if value is not None and value != []}
        for element in elements
    ]


def _is_root_namespace(element: Any) -> bool:
    return (
        isinstance(element, dict)
        and element.get(ELEMENT_TYPE_KEY) == "Namespace"
        and element.get("owningRelationship") is None
    )


def _apply_root_namespace_names(
    elements: list[dict[str, Any]],
    root_namespace_names: list[str] | None,
) -> list[dict[str, Any]]:
    if root_namespace_names is None:
        return elements
    root_elements = [element for element in elements if _is_root_namespace(element)]
    assert len(root_elements) == len(root_namespace_names)
    for element, name in zip(root_elements, root_namespace_names):
        element["qualifiedName"] = name
    return elements


def _normalize_model_sources(
    sysml_models: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    basenames = [Path(filename).name for filename, _text in sysml_models]
    if len(set(basenames)) != len(basenames):
        raise ValueError("sysml_models filenames must be unique after basename normalization")

    sources: list[tuple[str, str]] = []
    for filename, sysml_text in sysml_models:
        basename = Path(filename).name
        suffix = Path(basename).suffix.lower()
        if suffix not in {".sysml", ".kerml", ".syml"}:
            basename = f"{Path(basename).stem}.sysml"
        sources.append((basename, sysml_text))
    return sources


def _convert_sources_to_json(
    sources: list[tuple[str, str]],
    root_namespace_names: list[str] | None,
    json_out_path: str | None,
    minimal: bool,
    lib: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    # Full-form emission carries unresolved-reference recovery annotations
    # (recover_refs), without which partial models come back as
    # '<unresolved>'. Compact form keeps {"@ref": name} inline and needs no
    # recovery. The engine emits roots unnamed either way; naming is applied
    # below.
    elements = _engine.convert_sources_to_json(sources, minimal=minimal, lib=lib)
    elements = _strip_absent_properties(elements)
    elements = _apply_root_namespace_names(elements, root_namespace_names)

    json_string = json.dumps(elements, indent=2)
    if json_out_path is not None:
        with open(json_out_path, "w", encoding="utf-8") as f:
            f.write(json_string)

    return wrap_elements_as_payload(elements), json_string


def convert_sysml_file_textual_to_json(
    sysml_file_path: str,
    json_out_path: str | None = None,
    minimal: bool = False,
) -> tuple[list[dict[str, Any]], str]:
    """Convert one textual SysML v2 file to Flexo interchange JSON.

    Single-file convenience wrapper over
    :func:`convert_sysml_files_textual_to_json`; see it for the full
    contract. The root namespace is named after the file's basename (Flexo
    convention).

    Args:
        sysml_file_path: Path to a ``.sysml``/``.kerml``/``.syml`` file,
            read as UTF-8.
        json_out_path: When given, the raw element array is also written
            here as indented JSON.
        minimal: Emit compact (minimal) form instead of the full property
            set. Compact form keeps ``{"@ref": name}`` references inline.

    Returns:
        ``(change_payload, json_string)`` where `change_payload` is the
        element list wrapped as Flexo change records
        (``{"payload": …, "identity": {"@id": …}}``, ``None`` values
        spelled as ``""``) and `json_string` is the unwrapped element array
        as indented JSON text.

    Raises:
        SysmlV2EngineError: If the engine fails to parse the model.
        OSError: If the file cannot be read (or `json_out_path` written).
    """
    return convert_sysml_files_textual_to_json(
        [sysml_file_path], json_out_path, minimal
    )


def convert_sysml_files_textual_to_json(
    sysml_file_paths: list[str],
    json_out_path: str | None = None,
    minimal: bool = False,
) -> tuple[list[dict[str, Any]], str]:
    """Convert several textual SysML v2 files into one interchange model.

    All files are parsed together as a single model (cross-file references
    resolve), producing one root namespace per file, named after the file's
    basename in input order.

    Args:
        sysml_file_paths: Paths to textual model files, read as UTF-8.
        json_out_path: When given, the raw element array is also written
            here as indented JSON.
        minimal: Emit compact (minimal) form instead of the full property
            set.

    Returns:
        ``(change_payload, json_string)``: the Flexo change-record list and
        the unwrapped element array as indented JSON text — see
        :func:`convert_sysml_file_textual_to_json`.

    Raises:
        SysmlV2EngineError: If the engine fails to parse the model.
        OSError: If a file cannot be read (or `json_out_path` written).
    """
    basenames = [Path(path).name for path in sysml_file_paths]
    sources = [
        (Path(path).name, Path(path).read_text(encoding="utf-8"))
        for path in sysml_file_paths
    ]
    return _convert_sources_to_json(
        sources,
        basenames,
        json_out_path,
        minimal,
    )


def convert_sysml_models_textual_to_json(
    sysml_models: list[tuple[str, str]],
    json_out_path: str | None = None,
    minimal: bool = False,
    environment_models: list[tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Convert in-memory textual SysML v2 models to interchange JSON.

    Like :func:`convert_sysml_files_textual_to_json` but for
    ``(filename, text)`` pairs that need not exist on disk. Filenames are
    reduced to their basenames (which must then be unique) and given a
    ``.sysml`` suffix when they carry none of ``.sysml``/``.kerml``/
    ``.syml``; root namespaces are named after the original basenames.

    Args:
        sysml_models: Non-empty list of ``(filename, sysml_text)`` pairs,
            parsed together as one model.
        json_out_path: When given, the raw element array is also written
            here as indented JSON.
        minimal: Emit compact (minimal) form instead of the full property
            set.
        environment_models: Optional extra ``(name, text)`` models staged
            as resolution context (a temporary library beside the standard
            library) rather than emitted in the output — e.g. installed
            libraries from
            :func:`~sysmlv2_flexo_bridge.library_sync.collect_installed_environment_models`.

    Returns:
        ``(change_payload, json_string)``: the Flexo change-record list and
        the unwrapped element array as indented JSON text — see
        :func:`convert_sysml_file_textual_to_json`.

    Raises:
        ValueError: If `sysml_models` is empty, or basenames collide after
            normalization.
        SysmlV2EngineError: If the engine fails to parse the model.
    """
    if not sysml_models:
        raise ValueError("sysml_models must not be empty")

    basenames = [Path(filename).name for filename, _text in sysml_models]
    sources = _normalize_model_sources(sysml_models)
    if not environment_models:
        return _convert_sources_to_json(sources, basenames, json_out_path, minimal)

    with tempfile.TemporaryDirectory(prefix="sysmlv2_flexo_bridge_models_") as tmp_dir:
        lib_dir = Path(tmp_dir) / "__lib__"
        lib_dir.mkdir()
        lib = _engine.stage_environment_lib(environment_models, os.fspath(lib_dir))
        return _convert_sources_to_json(
            sources,
            basenames,
            json_out_path,
            minimal,
            lib=lib,
        )


def convert_sysml_string_textual_to_json(
    sysml_model_string: str,
    json_out_path: str | None = None,
    minimal: bool = False,
) -> tuple[list[dict[str, Any]], str]:
    """Convert a textual SysML v2 string to Flexo interchange JSON.

    Args:
        sysml_model_string: Model text (one document).
        json_out_path: When given, the raw element array is also written
            here as indented JSON.
        minimal: Emit compact (minimal) form instead of the full property
            set.

    Returns:
        ``(change_payload, json_string)``: the Flexo change-record list and
        the unwrapped element array as indented JSON text — see
        :func:`convert_sysml_file_textual_to_json`. Unlike the file-based
        variants the root namespace is left unnamed (upstream behavior for
        string input).

    Raises:
        SysmlV2EngineError: If the engine fails to parse the model.
    """
    # flexo_syside left the root namespace unnamed for string input
    return _convert_sources_to_json(
        [("model.sysml", sysml_model_string)],
        None,
        json_out_path,
        minimal,
    )


def _unwrap_change_records(elements: list[Any]) -> list[dict[str, Any]]:
    if elements and all(
        isinstance(record, dict) and "payload" in record for record in elements
    ):
        return [record["payload"] for record in elements]
    return elements


def convert_json_to_sysml_textual(
    json_flexo: Any,
    debug: bool = False,
    make_root_namespace_first: bool = False,
    minimize_qualifications: bool = False,
) -> tuple[tuple[str, Any] | None, list[str]]:
    """Convert Flexo interchange JSON back to textual SysML v2 notation.

    Accepts either a bare element array or Flexo change records
    (``{"payload": …, "identity": …}`` — unwrapped automatically) and
    tolerates ``""`` standing in for ``null``. Multiple root namespaces are
    concatenated into one text; use
    :func:`~sysmlv2_flexo_bridge.core_multi_namespace.convert_json_to_sysml_textual_multi_namespace`
    to keep them separate. The standard library (``SYSMLV2_LIB``) is used to
    resolve library-typed payloads.

    Args:
        json_flexo: Interchange JSON as a dict (single element), list of
            elements/records, or JSON text.
        debug: Ignored; accepted for upstream signature compatibility.
        make_root_namespace_first: Reorder via
            :func:`make_root_namespace_first_legacy` before converting
            (legacy timestamp-stamped payloads only).
        minimize_qualifications: Print each reference with the shortest
            name that still resolves to the same element, instead of the
            fully qualified ``$::…`` spelling (see
            :func:`~sysmlv2_flexo_bridge._engine.convert_json_to_text`).

    Returns:
        ``((sysml_text, model), warnings)`` on success, where `sysml_text`
        is the recreated notation and `model` is a
        :class:`~sysmlv2_flexo_bridge.model_walk.JsonModel` over the input
        elements (with `sysml_text` attached for expression evaluation).
        Derived properties the input omits or leaves empty (a store may
        serve ``ownedElement`` or ``partDefinition`` as ``[]``) are filled
        from the engine's full form of the same model, so the walks see
        the model's children and types either way.
        On conversion failure, ``(None, warnings)`` with the failure
        described in `warnings`.

    Raises:
        TypeError: If `json_flexo` is not a dict, list, or str.
        ValueError: If `make_root_namespace_first` is set and no root
            namespace exists.
    """
    del debug
    from .core_multi_namespace import _normalize_json_input
    from .model_walk import JsonModel

    captured_warnings: list[str] = []

    if isinstance(json_flexo, (dict, list)):
        json_in = json.dumps(json_flexo, ensure_ascii=False)
    elif isinstance(json_flexo, str):
        json_in = json_flexo
    else:
        raise TypeError(
            f"json_flexo must be dict/list/str, got {type(json_flexo).__name__}"
        )

    json_import = (
        make_root_namespace_first_legacy(json_in)
        if make_root_namespace_first
        else json_in
    )

    elements = _unwrap_change_records(json.loads(json_import))
    elements = _normalize_json_input(elements)

    try:
        documents, derived = _engine.convert_json_to_text_and_full(
            json.dumps(elements, ensure_ascii=False),
            minimize_qualifications=minimize_qualifications,
        )
    except _engine.SysmlV2EngineError as exc:
        captured_warnings.append(f"Deserialization failed: {exc}")
        return None, captured_warnings

    sysml_text = "\n".join(text for _name, text in documents)
    model = JsonModel(elements, sysml_text, derived=derived)
    return (sysml_text, model), captured_warnings
