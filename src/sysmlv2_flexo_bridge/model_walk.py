"""Model navigation helpers over interchange JSON.

flexo_syside exposed these walks over live engine objects; the bridge walks
the interchange JSON directly. `JsonModel` / `JsonElement` provide the small
slice of the upstream object surface the walks relied on (`name`,
`owned_elements` with `for_each`, `try_cast`), so notebook call sites keep
working after the import switch. Expression evaluation runs the sysmlv2
engine in-process.
"""

from __future__ import annotations

from typing import Any, Iterator

from . import _engine

_LITERAL_NUMBER_TYPES = {"LiteralRational", "LiteralInteger"}

_EXPRESSION_TYPES_SUFFIXES = ("Expression",)


class _ElementList(list):
    """List of :class:`JsonElement` with the upstream `for_each` helper."""

    def for_each(self, fn) -> None:
        """Call `fn` once per element, in order (returns nothing)."""
        for item in self:
            fn(item)


class JsonElement:
    """A single interchange-JSON element with flexo_syside_lib-flavoured accessors.

    Wraps one element dictionary from an interchange payload and resolves
    reference-valued properties (``{"@id": …}``) against the owning
    :class:`JsonModel`, recreating the small slice of the upstream engine
    object surface the walk helpers and notebooks rely on. Instances are
    created by :class:`JsonModel`; they hold a reference to the underlying
    dict, not a copy.
    """

    def __init__(self, data: dict[str, Any], model: "JsonModel"):
        """Bind an element dictionary to the model used for reference lookup.

        Args:
            data: The element's interchange-JSON dictionary (kept by
                reference).
            model: The model that indexes all elements by ``@id``.
        """
        self._data = data
        self._model = model

    @property
    def data(self) -> dict[str, Any]:
        """The underlying interchange-JSON dictionary (not a copy)."""
        return self._data

    @property
    def element_type(self) -> str | None:
        """The element's metaclass name (``@type``), e.g. ``"PartUsage"``."""
        return self._data.get("@type")

    @property
    def element_id(self) -> str | None:
        """The element's identifier (``@id``), if present."""
        return self._data.get("@id")

    @property
    def name(self) -> str | None:
        """The effective name: ``name``, falling back to ``declaredName``."""
        return self._data.get("name") or self._data.get("declaredName")

    @property
    def declared_name(self) -> str | None:
        """The declared name only (no fallback), if present."""
        return self._data.get("declaredName")

    @property
    def qualified_name(self) -> str | None:
        """The fully qualified name (``qualifiedName``), if present."""
        return self._data.get("qualifiedName")

    @property
    def value(self) -> Any:
        """The literal ``value`` property (for ``Literal*`` elements)."""
        return self._data.get("value")

    def _resolve_refs(self, key: str) -> "_ElementList":
        refs = self._data.get(key)
        if refs is None:
            return _ElementList()
        if isinstance(refs, dict):
            refs = [refs]
        resolved = _ElementList()
        for ref in refs:
            ref_id = ref.get("@id") if isinstance(ref, dict) else ref
            element = self._model.by_id(ref_id) if isinstance(ref_id, str) else None
            if element is not None:
                resolved.append(element)
        return resolved

    @property
    def owned_elements(self) -> "_ElementList":
        """Directly owned elements (resolved ``ownedElement`` references).

        References whose target is absent from the model are silently
        dropped. The returned list supports ``for_each(fn)``.
        """
        return self._resolve_refs("ownedElement")

    @property
    def part_definitions(self) -> "_ElementList":
        """The defining part definitions of a usage element.

        Resolves the first non-empty of ``partDefinition``, ``definition``,
        and ``occurrenceDefinition``; empty when none resolve.
        """
        for key in ("partDefinition", "definition", "occurrenceDefinition"):
            resolved = self._resolve_refs(key)
            if resolved:
                return resolved
        return _ElementList()

    def try_cast(self, element_type: Any) -> "JsonElement | None":
        """Return `self` when this element is of the given metaclass, else ``None``.

        Args:
            element_type: A metaclass name (str) or anything with a
                ``__name__`` (e.g. a class object) — matched exactly
                against ``@type``, with no subtype awareness.

        Returns:
            This element on a match, ``None`` otherwise — mirroring the
            upstream engine's `try_cast`.
        """
        wanted = element_type if isinstance(element_type, str) else getattr(
            element_type, "__name__", str(element_type)
        )
        return self if self.element_type == wanted else None

    def cast(self, element_type: Any) -> "JsonElement":
        """Like :meth:`try_cast`, but a failed match raises.

        Args:
            element_type: A metaclass name (str) or anything with a
                ``__name__``.

        Returns:
            This element.

        Raises:
            TypeError: If the element's ``@type`` does not match.
        """
        result = self.try_cast(element_type)
        if result is None:
            raise TypeError(f"Element is {self.element_type}, not {element_type}")
        return result

    def __repr__(self) -> str:
        return f"JsonElement({self.element_type}, {self.name or self.element_id})"


def _fill_derived(elements: list[dict[str, Any]], derived: list[dict[str, Any]]) -> None:
    """Fill, in place, the properties each element omits or leaves empty.

    The walks read derived properties (``ownedElement``, ``partDefinition``,
    a redefinition's effective ``name``). A store may serve those empty and
    keep only what they derive from (``ownedRelationship`` and the
    relationships it owns), so the walk would see no children and no types.
    `derived` is the engine's full form of the same model: each element
    takes from its namesake (same ``@id``) every property it lacks or holds
    as an empty list, where the engine's value is not empty. Values the
    payload carries are kept, and nothing is filled with ``null``.
    """
    by_id = {
        element.get("@id"): element
        for element in derived
        if isinstance(element, dict) and element.get("@id")
    }
    for element in elements:
        if not isinstance(element, dict):
            continue
        full = by_id.get(element.get("@id"))
        if not full:
            continue
        for key, value in full.items():
            if value is None or value == [] or value == "":
                continue
            current = element.get(key)
            if key not in element or current is None or current == []:
                element[key] = value


class JsonModel:
    """Interchange-JSON model: element index plus the recreated textual form.

    The bridge's stand-in for the upstream engine model object: it wraps a
    list of interchange elements as :class:`JsonElement` instances, indexes
    them by ``@id`` for reference resolution, and optionally carries the
    model's recreated textual notation (`sysml_text`), which
    :func:`find_expression_attribute_values` evaluates against.
    ``convert_json_to_sysml_textual`` returns one of these as the second
    member of its result pair.
    """

    def __init__(
        self,
        elements: list[dict[str, Any]],
        sysml_text: str | None = None,
        derived: list[dict[str, Any]] | None = None,
    ):
        """Index interchange elements, optionally attaching the textual form.

        Args:
            elements: Raw interchange element dictionaries (non-dict
                entries are ignored). Held by reference.
            sysml_text: The model's textual notation, when known; required
                only for expression evaluation.
            derived: The engine's full form of the same model (see
                :func:`_fill_derived`), filling the properties `elements`
                omits or leaves empty.
        """
        if derived:
            _fill_derived(elements, derived)
        self._elements = [
            JsonElement(element, self)
            for element in elements
            if isinstance(element, dict)
        ]
        self._by_id = {
            element.element_id: element
            for element in self._elements
            if element.element_id
        }
        self.sysml_text = sysml_text

    def by_id(self, element_id: str) -> JsonElement | None:
        """Look up an element by its ``@id``.

        Args:
            element_id: The identifier to resolve.

        Returns:
            The matching element, or ``None`` when absent.
        """
        return self._by_id.get(element_id)

    @property
    def elements(self) -> list[JsonElement]:
        """All elements in payload order (a fresh list each access)."""
        return list(self._elements)

    @property
    def root_namespaces(self) -> list[JsonElement]:
        """Every root namespace (``Namespace`` whose ``owningRelationship`` is absent or null)."""
        return [
            element
            for element in self._elements
            if element.element_type == "Namespace"
            and element.data.get("owningRelationship") is None
        ]

    @property
    def root_node(self) -> JsonElement | None:
        """The first root namespace, or ``None`` for a rootless payload."""
        roots = self.root_namespaces
        return roots[0] if roots else None

    @property
    def document(self) -> "JsonModel":
        """This model itself.

        The upstream library exposed the root via
        ``model.document.root_node``; keeping that spelling lets notebooks
        switch with an import change only.
        """
        return self

    def __iter__(self) -> Iterator[JsonElement]:
        """Iterate over all elements in payload order."""
        return iter(self._elements)


def children_iter(elem: JsonElement) -> list[JsonElement]:
    """Return an element's directly owned children as a plain list.

    Args:
        elem: The element whose ``owned_elements`` to enumerate.

    Returns:
        The owned elements, or ``[]`` when there are none.
    """
    children = getattr(elem, "owned_elements", None)
    if not children:
        return []
    return list(children)


def find_partusage_by_definition(
    elem: JsonElement,
    defining_part_name: str,
    usage_name: str | None = None,
):
    """Find the first ``PartUsage`` typed by a given part definition.

    Depth-first search from `elem` (inclusive) for a ``PartUsage`` whose
    :attr:`~JsonElement.part_definitions` include one named
    `defining_part_name`. Document order wins: a matching ancestor is
    preferred over its descendants.

    Args:
        elem: Subtree root to search, e.g. ``model.root_node``.
        defining_part_name: Name of the defining ``PartDefinition`` to
            match.
        usage_name: When given, the usage's own name must also equal this.

    Returns:
        The matching :class:`JsonElement`, or ``None`` when nothing in the
        subtree matches.
    """
    def has_matching_def(node: JsonElement) -> bool:
        if not node.try_cast("PartUsage"):
            return False
        for pd in node.part_definitions:
            if pd.name == defining_part_name:
                return True
        return False

    def matches_usage_name(node: JsonElement) -> bool:
        if usage_name is None:
            return True
        return node.name == usage_name

    def dfs(node: JsonElement):
        is_part = bool(node.try_cast("PartUsage"))
        here_matches = is_part and has_matching_def(node) and matches_usage_name(node)

        subtree_has_match = here_matches
        child_found = None

        for child in children_iter(node):
            found, child_has = dfs(child)
            subtree_has_match = subtree_has_match or child_has or (found is not None)
            if found is not None and child_found is None:
                child_found = found

        if here_matches:
            return node, True

        if child_found is not None:
            return child_found, True

        return None, subtree_has_match

    found, _ = dfs(elem)
    return found


def find_component_partusage(elem: JsonElement):
    """Find the first part nested directly under a ``Component``-typed part.

    Depth-first search from `elem` (inclusive) for a ``PartUsage`` whose
    defining part definition is named ``Component``; returns that usage's
    first direct ``PartUsage`` child — i.e. the first component member, not
    the component holder itself.

    Args:
        elem: Subtree root to search, e.g. ``model.root_node``.

    Returns:
        The child :class:`JsonElement`, or ``None`` when no
        ``Component``-typed part with a ``PartUsage`` child exists.
    """
    def is_component_partusage(node: JsonElement) -> bool:
        pu = node.try_cast("PartUsage")
        if not pu:
            return False
        for pd in pu.part_definitions:
            if pd.name == "Component":
                return True
        return False

    def first_direct_partusage_child(node: JsonElement):
        for child in children_iter(node):
            if child.try_cast("PartUsage"):
                return child
        return None

    def dfs(node: JsonElement):
        if is_component_partusage(node):
            direct_child = first_direct_partusage_child(node)
            if direct_child is not None:
                return direct_child

        for child in children_iter(node):
            found = dfs(child)
            if found is not None:
                return found

        return None

    return dfs(elem)


def walk_ownership_tree(element: JsonElement, level: int = 0) -> None:
    """Print the ownership tree under an element, indented by depth.

    Walks ``owned_elements`` recursively and prints one line per named
    element. ``AttributeUsage`` elements print as ``name = value`` when
    their first owned element is a literal number, or ``name <type>``
    otherwise; unnamed non-attribute elements are skipped (their children
    still print).

    Args:
        element: Subtree root to walk, e.g. ``model.root_node``.
        level: Starting indentation depth (two spaces per level).

    Returns:
        None; output goes to stdout.
    """
    if element.try_cast("AttributeUsage"):
        attr = element.cast("AttributeUsage")
        expression_a1 = next(iter(attr.owned_elements), None)
        if (
            expression_a1 is not None
            and expression_a1.element_type in _LITERAL_NUMBER_TYPES
        ):
            print("  " * level, f"{attr.name} = {expression_a1.value}")
        else:
            print("  " * level, f"{attr.name}", type(expression_a1))
    elif element.name is not None:
        print("  " * level, element.name)

    element.owned_elements.for_each(
        lambda owned_element: walk_ownership_tree(owned_element, level + 1)
    )


def find_part_by_name(element: JsonElement, name: str, part_level: int = 0):
    """Find a ``PartUsage`` by name, printing each part visited.

    Depth-first search from `element` (inclusive). Every ``PartUsage``
    encountered is printed indented by its part-nesting depth (a debugging
    aid inherited from upstream), and the first one whose name equals
    `name` is returned.

    Args:
        element: Subtree root to search, e.g. ``model.root_node``.
        name: Part usage name to match exactly.
        part_level: Starting indentation depth for the printed trace.

    Returns:
        The matching :class:`JsonElement`, or ``None`` when no part has
        that name.
    """
    part = element.try_cast("PartUsage")
    if part:
        print("  " * part_level + (part.name or ""))
        if part.name == name:
            return part
        part_level += 1

    for child in children_iter(element):
        found = find_part_by_name(child, name, part_level)
        if found is not None:
            return found

    return None


def _is_expression_type(element_type: str | None) -> bool:
    if element_type is None:
        return False
    return element_type == "Expression" or element_type.endswith(
        _EXPRESSION_TYPES_SUFFIXES
    ) or element_type.startswith("Literal")


def find_expression_attribute_values(element: JsonElement, level: int = 0) -> None:
    """Print evaluated values of expression-valued attributes in the subtree.

    Collects every ``AttributeUsage`` under `element` (inclusive) whose
    first owned element is an expression (``Expression``, ``*Expression``,
    or ``Literal*``), evaluates the model's recreated textual form with the
    sysmlv2 engine in-process, and prints ``qualified.name: value`` for
    each attribute the evaluation produced a value for. Values render as in
    the toolkit's evaluation report (booleans lowercase, integral floats as
    integers, strings quoted, quantities as ``magnitude [unit]``).

    Args:
        element: Subtree root to search; its model must carry
            ``sysml_text`` — i.e. come from
            ``convert_json_to_sysml_textual``.
        level: Ignored; accepted for upstream signature compatibility.

    Returns:
        None; output goes to stdout (nothing prints when no expression
        attributes exist or none evaluate).

    Raises:
        RuntimeError: If the element's model has no textual form attached.
    """
    del level
    model = element._model
    if model.sysml_text is None:
        raise RuntimeError(
            "find_expression_attribute_values requires a model with textual form "
            "(obtained from convert_json_to_sysml_textual)"
        )

    targets: list[JsonElement] = []

    def collect(node: JsonElement) -> None:
        if node.try_cast("AttributeUsage"):
            expression = next(iter(node.owned_elements), None)
            if expression is not None and _is_expression_type(expression.element_type):
                targets.append(node)
        for child in children_iter(node):
            collect(child)

    collect(element)
    if not targets:
        return

    values_by_name = _engine.evaluate_attributes(model.sysml_text)

    for attr in targets:
        name = attr.qualified_name or attr.declared_name or "<unnamed>"
        short_name = attr.name or attr.declared_name
        result = values_by_name.get(name) or (
            values_by_name.get(short_name) if short_name else None
        )
        if result is not None:
            print(f"{name}: {result}")
