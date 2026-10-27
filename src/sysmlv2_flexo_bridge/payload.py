"""Flexo change-record payload shaping helpers.

Mirrors flexo_syside_lib.payload: the small JSON transformations applied
when turning raw interchange elements into the change-record shape the
Flexo MMS SysML v2 service accepts (``{"payload": …, "identity": …}`` with
``""`` standing in for ``null``).
"""

from __future__ import annotations

from typing import Any


ELEMENT_TYPE_KEY = "@type"
"""Property key holding an interchange element's metaclass name."""


def replace_none_with_empty(obj: Any) -> Any:
    """Recursively replace ``None`` dictionary values with ``""``.

    Flexo change-record payloads spell absent values as empty strings; this
    applies that spelling. Dictionaries and lists are rebuilt recursively;
    only dictionary *values* that are ``None`` are converted (a bare
    ``None`` list item or scalar passes through unchanged).

    Args:
        obj: Any JSON-like structure (dict / list / scalar).

    Returns:
        A structurally-equal copy with ``None`` dict values as ``""``.
    """
    if isinstance(obj, dict):
        return {
            key: replace_none_with_empty(value) if value is not None else ""
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [replace_none_with_empty(value) for value in obj]
    return obj


def remove_uri_fields(obj: Any) -> Any:
    """Recursively remove all ``@uri`` fields from a JSON-like structure.

    Server responses may decorate elements with ``@uri`` bookkeeping keys
    that are not part of the interchange payload; this strips them at every
    nesting level.

    Args:
        obj: Any JSON-like structure (dict / list / scalar).

    Returns:
        A structurally-equal copy without ``@uri`` keys.
    """
    if isinstance(obj, dict):
        return {
            key: remove_uri_fields(value)
            for key, value in obj.items()
            if key != "@uri"
        }
    if isinstance(obj, list):
        return [remove_uri_fields(item) for item in obj]
    return obj


def wrap_elements_as_payload(data: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Wrap raw interchange elements as Flexo change records.

    Each element becomes ``{"payload": element, "identity": {"@id": id}}``
    (``identity`` is ``{}`` when the element has no ``@id``), with ``None``
    values respelled as ``""`` via :func:`replace_none_with_empty`. This is
    the shape the ``convert_sysml_*_to_json`` entry points return as their
    first result and the shape the committer sends to the server.

    Args:
        data: Raw interchange element dictionaries.

    Returns:
        A new list of change-record dictionaries, one per element, in input
        order.
    """
    transformed: list[dict[str, Any]] = []

    for element in data:
        clean_element = replace_none_with_empty(element)
        identity = {"@id": clean_element.get("@id")} if "@id" in clean_element else {}
        transformed.append({
            "payload": clean_element,
            "identity": identity,
        })

    return transformed


def apply_root_namespace_name(
    full_json_elements: list[dict[str, Any]],
    root_name: str | None,
) -> list[dict[str, Any]]:
    """Name the first root namespace in an element list.

    Sets ``qualifiedName`` on the first ``Namespace`` element that has no
    ``owningRelationship`` (the document root). The list is modified in
    place and also returned.

    Args:
        full_json_elements: Raw interchange element dictionaries.
        root_name: Name to apply; ``None`` makes this a no-op.

    Returns:
        The same list, with the root (if any) renamed.
    """
    if root_name is None:
        return full_json_elements

    for element in full_json_elements:
        if (
            element.get(ELEMENT_TYPE_KEY) == "Namespace"
            and element.get("owningRelationship") is None
        ):
            element["qualifiedName"] = root_name
            break
    return full_json_elements
