"""Multi-root-namespace JSON handling.

The pure-JSON helpers (root discovery, normalization, document splitting) are
carried over from flexo_syside_lib unchanged; only the JSON→text conversion
at the bottom is reimplemented over the sysmlv2 engine.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from . import _engine
from .payload import ELEMENT_TYPE_KEY


def _normalize_json_input(json_flexo: Any) -> List[Dict[str, Any]]:
    if isinstance(json_flexo, str):
        data = json.loads(json_flexo)
    elif isinstance(json_flexo, list):
        data = json_flexo
    elif isinstance(json_flexo, dict):
        data = [json_flexo]
    else:
        raise TypeError(
            f"json_flexo must be dict/list/str, got {type(json_flexo).__name__}"
        )

    def normalize_empty_strings(element: Any) -> Any:
        if isinstance(element, dict):
            return {key: normalize_empty_strings(value) for key, value in element.items()}
        if isinstance(element, list):
            return [normalize_empty_strings(value) for value in element]
        if element == "":
            return None
        return element

    normalized = normalize_empty_strings(data)
    if not isinstance(normalized, list):
        raise TypeError("json_flexo must decode to a top-level list or dict")
    return normalized


def _is_root_namespace(element: Any) -> bool:
    return (
        isinstance(element, dict)
        and element.get(ELEMENT_TYPE_KEY) == "Namespace"
        and element.get("owningRelationship") is None
    )


def _root_namespace_name(element: Dict[str, Any]) -> str:
    return (
        element.get("qualifiedName")
        or element.get("name")
        or element.get("@id")
        or "<unnamed root namespace>"
    )


def find_root_namespaces(json_flexo: Any) -> List[Tuple[int, Dict[str, Any]]]:
    """Locate every root namespace in interchange JSON.

    A root namespace is a ``Namespace`` element with no
    ``owningRelationship`` property — the Flexo convention for a document
    root. Input is normalized first (``""`` values become ``None``; a dict
    is treated as a one-element list; a string is parsed as JSON).

    Args:
        json_flexo: Interchange JSON as a dict, list of elements, or JSON
            text.

    Returns:
        ``(index, element)`` pairs in document order, where `index` is the
        element's position in the normalized top-level list.

    Raises:
        TypeError: If `json_flexo` is not a dict, list, or str (or decodes
            to something else).
        ValueError: If no root namespace is present.
    """
    elements = _normalize_json_input(json_flexo)
    roots = [
        (index, element)
        for index, element in enumerate(elements)
        if _is_root_namespace(element)
    ]
    if not roots:
        raise ValueError("No root namespace found")
    return roots


def get_root_namespace_names(json_flexo: Any) -> List[str]:
    """Name every root namespace in interchange JSON, in document order.

    Each root's display name is its ``qualifiedName``, else ``name``, else
    ``@id``, else the placeholder ``"<unnamed root namespace>"``. In Flexo
    models these names carry the source file names.

    Args:
        json_flexo: Interchange JSON as a dict, list of elements, or JSON
            text.

    Returns:
        One name per root namespace.

    Raises:
        TypeError: If `json_flexo` is not a dict, list, or str.
        ValueError: If no root namespace is present.
    """
    return [_root_namespace_name(element) for _, element in find_root_namespaces(json_flexo)]


def make_root_namespace_first(json_flexo: Any, root_index: int) -> str:
    """Move the root namespace at `root_index` to the front of the array.

    Args:
        json_flexo: Interchange JSON as a dict, list of elements, or JSON
            text.
        root_index: Position (in the normalized top-level list) of the root
            namespace to promote — e.g. an index from
            :func:`find_root_namespaces`.

    Returns:
        JSON text of the reordered element array (also ``""``→``null``
        normalized).

    Raises:
        TypeError: If `json_flexo` is not a dict, list, or str.
        IndexError: If `root_index` is out of range.
        ValueError: If the element at `root_index` is not a root namespace.
    """
    elements = _normalize_json_input(json_flexo)
    if root_index < 0 or root_index >= len(elements):
        raise IndexError(f"root_index {root_index} out of range")
    if not _is_root_namespace(elements[root_index]):
        raise ValueError(f"Element at index {root_index} is not a root namespace")

    reordered = list(elements)
    reordered.insert(0, reordered.pop(root_index))
    return json.dumps(reordered, ensure_ascii=False)


def _extract_reference_id(value: Any) -> str | None:
    if isinstance(value, dict):
        ref_id = value.get("@id")
        return ref_id if isinstance(ref_id, str) and ref_id else None
    if isinstance(value, str) and value:
        return value
    return None


def _extract_reference_ids(value: Any) -> List[str]:
    if isinstance(value, dict):
        ref_id = _extract_reference_id(value)
        return [ref_id] if ref_id is not None else []
    if isinstance(value, list):
        result: List[str] = []
        for item in value:
            result.extend(_extract_reference_ids(item))
        return result
    ref_id = _extract_reference_id(value)
    return [ref_id] if ref_id is not None else []


def _split_root_namespace_documents(
    json_flexo: Any,
) -> List[Tuple[str, str]]:
    elements = _normalize_json_input(json_flexo)
    roots = find_root_namespaces(elements)
    root_indices_by_id = {
        root_element["@id"]: root_index
        for root_index, root_element in roots
        if isinstance(root_element.get("@id"), str)
    }
    root_ids_in_order = [
        element_id
        for _index, root_element in roots
        for element_id in [_extract_reference_id(root_element.get("@id"))]
        if element_id is not None
    ]
    root_names_by_id = {
        root_element["@id"]: _root_namespace_name(root_element)
        for _index, root_element in roots
        if isinstance(root_element.get("@id"), str)
    }
    elements_by_id = {
        element["@id"]: element
        for element in elements
        if isinstance(element, dict) and isinstance(element.get("@id"), str)
    }
    ownership_reference_keys = (
        "owningRelatedElement",
        "ownedRelatedElement",
        "memberElement",
        "feature",
        "ownedMember",
        "ownedMemberElement",
        "ownedMemberFeature",
        "ownedElement",
        "owningNamespace",
        "owningType",
        "featuringType",
        "typedFeature",
    )
    incoming_ownership_refs: Dict[str, List[str]] = {}
    for owner_id, owner_element in elements_by_id.items():
        for key in ownership_reference_keys:
            for referenced_id in _extract_reference_ids(owner_element.get(key)):
                incoming_ownership_refs.setdefault(referenced_id, []).append(owner_id)
    resolved_root_by_id: Dict[str, str | None] = {}

    def resolve_root_id(
        element_id: str,
        active_ids: set[str] | None = None,
    ) -> str | None:
        if element_id in resolved_root_by_id:
            return resolved_root_by_id[element_id]
        if active_ids is None:
            active_ids = set()
        if element_id in active_ids:
            return None
        active_ids = set(active_ids)
        active_ids.add(element_id)

        visited: List[str] = []
        current_id: str | None = element_id
        root_id: str | None = None

        while current_id is not None:
            if current_id in resolved_root_by_id:
                root_id = resolved_root_by_id[current_id]
                break
            if current_id in visited:
                root_id = None
                break
            visited.append(current_id)
            current_element = elements_by_id.get(current_id)
            if current_element is None:
                root_id = None
                break
            if _is_root_namespace(current_element):
                root_id = current_id
                break
            owning_relationship_id = _extract_reference_id(
                current_element.get("owningRelationship")
            )
            if owning_relationship_id is not None:
                current_id = owning_relationship_id
                continue

            candidate_root_ids = {
                candidate_root_id
                for key in ownership_reference_keys
                for referenced_id in _extract_reference_ids(current_element.get(key))
                for candidate_root_id in [resolve_root_id(referenced_id, active_ids)]
                if candidate_root_id is not None
            }
            if len(candidate_root_ids) == 1:
                root_id = next(iter(candidate_root_ids))
            else:
                root_id = None
            break

        for visited_id in visited:
            resolved_root_by_id[visited_id] = root_id
        return root_id

    document_elements_by_root_id: Dict[str, List[Dict[str, Any]]] = {
        root_id: [] for root_id in root_ids_in_order
    }
    unassigned_elements: List[Dict[str, Any]] = []

    for element in elements:
        if not isinstance(element, dict):
            continue
        element_id = _extract_reference_id(element.get("@id"))
        if element_id is None:
            unassigned_elements.append(element)
            continue
        root_id = resolve_root_id(element_id)
        if root_id is None or root_id not in document_elements_by_root_id:
            unassigned_elements.append(element)
            continue
        document_elements_by_root_id[root_id].append(element)

    # Second pass: infer root from incoming ownership-like relationships that point at
    # the element, e.g. membership elements that reference their members.
    changed = True
    while changed and unassigned_elements:
        changed = False
        still_unassigned: List[Dict[str, Any]] = []
        for element in unassigned_elements:
            element_id = _extract_reference_id(element.get("@id"))
            if element_id is None:
                still_unassigned.append(element)
                continue

            candidate_root_ids = {
                candidate_root_id
                for owner_id in incoming_ownership_refs.get(element_id, [])
                for candidate_root_id in [resolve_root_id(owner_id)]
                if candidate_root_id is not None
            }
            if len(candidate_root_ids) != 1:
                still_unassigned.append(element)
                continue

            inferred_root_id = next(iter(candidate_root_ids))
            document_elements_by_root_id[inferred_root_id].append(element)
            resolved_root_by_id[element_id] = inferred_root_id
            changed = True

        unassigned_elements = still_unassigned

    # Last-resort fallback for valid elements that do not expose ownership links directly.
    # Use their original position relative to root namespaces, which matches our own serializer
    # and remains a pragmatic fallback for Flexo server responses with sparse ownership fields.
    still_unassigned: List[Dict[str, Any]] = []
    for element in unassigned_elements:
        try:
            element_index = elements.index(element)
        except ValueError:
            still_unassigned.append(element)
            continue

        fallback_root_id: str | None = None
        for root_id, root_index in sorted(
            root_indices_by_id.items(), key=lambda item: item[1]
        ):
            if root_index <= element_index:
                fallback_root_id = root_id
            else:
                break

        if fallback_root_id is None:
            still_unassigned.append(element)
            continue
        document_elements_by_root_id[fallback_root_id].append(element)

    unassigned_elements = still_unassigned

    documents: List[Tuple[str, str]] = []
    for _root_index, root_namespace in roots:
        root_id = root_namespace.get("@id")
        if not isinstance(root_id, str):
            continue
        root_name = root_names_by_id[root_id]
        document_elements = list(document_elements_by_root_id[root_id])
        root_positions = [
            index
            for index, element in enumerate(document_elements)
            if _extract_reference_id(element.get("@id")) == root_id
        ]
        if root_positions:
            root_position = root_positions[0]
            document_elements.insert(0, document_elements.pop(root_position))
        if document_elements:
            documents.append((root_name, json.dumps(document_elements, ensure_ascii=False)))

    if unassigned_elements:
        unassigned_ids = [
            element.get("@id")
            for element in unassigned_elements
            if isinstance(element.get("@id"), str)
        ]
        raise ValueError(
            "Could not assign some elements to a root namespace via owningRelationship: "
            + ", ".join(unassigned_ids[:10])
        )

    return documents


def _match_documents_to_roots(
    root_names: List[str],
    documents: List[Tuple[str, str]],
) -> List[Tuple[str, str]]:
    """Pair split output documents with root namespace names.

    The engine names split units after the root namespaces, so an exact match is
    the normal case; unmatched leftovers (e.g. sanitized characters in legacy
    timestamp names) fall back to positional pairing.
    """
    remaining = list(documents)
    results: List[Tuple[str, str]] = []
    unmatched_roots: List[str] = []
    for root_name in root_names:
        hit = next(
            (pair for pair in remaining if pair[0] in (root_name, f"{root_name}.sysml")),
            None,
        )
        if hit is not None:
            remaining.remove(hit)
            results.append((root_name, hit[1]))
        else:
            unmatched_roots.append(root_name)
    for root_name, (_file_name, text) in zip(unmatched_roots, remaining):
        results.append((root_name, text))
    return results


def convert_json_to_sysml_textual_multi_namespace(
    json_flexo: Any, debug: bool = False
) -> Tuple[List[Tuple[str, str]], List[str]]:
    """Convert interchange JSON to text, one document per root namespace.

    The multi-root counterpart of
    :func:`~sysmlv2_flexo_bridge.serde.convert_json_to_sysml_textual`:
    instead of concatenating, each root namespace becomes its own textual
    document. Change-record wrapping and ``""``-for-``null`` are handled as
    there. With a single root the model converts unsplit; with several, the
    engine splits by root namespace and the resulting units are matched
    back to the root names (exact name match first, positional fallback).

    Args:
        json_flexo: Interchange JSON as a dict, list of elements/records,
            or JSON text.
        debug: Ignored; accepted for upstream signature compatibility.

    Returns:
        ``(documents, warnings)`` where `documents` is a list of
        ``(root_namespace_name, sysml_text)`` pairs in root order. On
        conversion failure `documents` is empty and `warnings` describes
        the failure.

    Raises:
        TypeError: If `json_flexo` is not a dict, list, or str.
        ValueError: If no root namespace is present.
    """
    del debug
    from .serde import _unwrap_change_records

    elements = _unwrap_change_records(
        json.loads(json_flexo) if isinstance(json_flexo, str) else json_flexo
    )
    elements = _normalize_json_input(elements)
    roots = find_root_namespaces(elements)
    root_names = [_root_namespace_name(root) for _index, root in roots]

    captured_warnings: List[str] = []
    elements_json = json.dumps(elements, ensure_ascii=False)

    try:
        if len(roots) == 1:
            documents = _engine.convert_json_to_text(elements_json)
            return [(root_names[0], documents[0][1])], captured_warnings

        documents = _engine.convert_json_to_text(elements_json, split=True)
    except _engine.SysmlV2EngineError as exc:
        captured_warnings.append(f"Deserialization failed: {exc}")
        return [], captured_warnings

    return _match_documents_to_roots(root_names, documents), captured_warnings
