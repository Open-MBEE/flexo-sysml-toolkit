import json
import pytest

from sysmlv2_flexo_bridge.core_multi_namespace import (
    _split_root_namespace_documents,
    convert_json_to_sysml_textual_multi_namespace,
    find_root_namespaces,
    get_root_namespace_names,
    make_root_namespace_first,
)


def test_find_root_namespaces_returns_all_roots():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "qualifiedName": "2020-01-01T00:00:00Z"},
        {"@id": "el-1", "@type": "PartDefinition"},
        {"@id": "ns-2", "@type": "Namespace", "name": "Second"},
    ]
    roots = find_root_namespaces(data)
    assert [index for index, _ in roots] == [0, 2]
    assert [root["@id"] for _, root in roots] == ["ns-1", "ns-2"]


def test_get_root_namespace_names_uses_fallbacks():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "name": "Alpha", "qualifiedName": "alpha.sysml"},
        {"@id": "ns-2", "@type": "Namespace", "qualifiedName": "2021-01-01T00:00:00Z"},
        {"@id": "ns-3", "@type": "Namespace"},
    ]
    assert get_root_namespace_names(data) == ["alpha.sysml", "2021-01-01T00:00:00Z", "ns-3"]


def test_make_root_namespace_first_moves_requested_root():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "name": "Alpha"},
        {"@id": "el-1", "@type": "PartDefinition"},
        {"@id": "ns-2", "@type": "Namespace", "name": "Beta"},
    ]
    reordered = json.loads(make_root_namespace_first(data, 2))
    assert reordered[0]["@id"] == "ns-2"
    assert reordered[1]["@id"] == "ns-1"


def test_split_root_namespace_documents_preserves_document_chunks():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "qualifiedName": "alpha.sysml"},
        {"@id": "rel-1", "@type": "OwningMembership", "owningRelationship": {"@id": "ns-1"}},
        {"@id": "pkg-1", "@type": "Package", "declaredName": "Alpha", "owningRelationship": {"@id": "rel-1"}},
        {"@id": "ns-2", "@type": "Namespace", "qualifiedName": "beta.sysml"},
        {"@id": "rel-2", "@type": "OwningMembership", "owningRelationship": {"@id": "ns-2"}},
        {"@id": "pkg-2", "@type": "Package", "declaredName": "Beta", "owningRelationship": {"@id": "rel-2"}},
    ]
    documents = _split_root_namespace_documents(data)
    assert [name for name, _ in documents] == ["alpha.sysml", "beta.sysml"]
    assert [element["@id"] for element in json.loads(documents[0][1])] == ["ns-1", "rel-1", "pkg-1"]
    assert [element["@id"] for element in json.loads(documents[1][1])] == ["ns-2", "rel-2", "pkg-2"]


def test_split_root_namespace_documents_groups_interleaved_elements_by_ownership():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "qualifiedName": "alpha.sysml"},
        {"@id": "ns-2", "@type": "Namespace", "qualifiedName": "beta.sysml"},
        {"@id": "rel-1", "@type": "OwningMembership", "owningRelationship": {"@id": "ns-1"}},
        {"@id": "rel-2", "@type": "OwningMembership", "owningRelationship": {"@id": "ns-2"}},
        {"@id": "pkg-2", "@type": "Package", "declaredName": "Beta", "owningRelationship": {"@id": "rel-2"}},
        {"@id": "pkg-1", "@type": "Package", "declaredName": "Alpha", "owningRelationship": {"@id": "rel-1"}},
    ]

    documents = _split_root_namespace_documents(data)

    assert [name for name, _ in documents] == ["alpha.sysml", "beta.sysml"]
    assert [element["@id"] for element in json.loads(documents[0][1])] == ["ns-1", "rel-1", "pkg-1"]
    assert [element["@id"] for element in json.loads(documents[1][1])] == ["ns-2", "rel-2", "pkg-2"]


def test_split_root_namespace_documents_infers_root_from_ownership_related_fields():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "qualifiedName": "alpha.sysml"},
        {"@id": "pkg-1", "@type": "Package", "declaredName": "Alpha"},
        {
            "@id": "rel-1",
            "@type": "OwningMembership",
            "owningRelatedElement": {"@id": "ns-1"},
            "ownedRelatedElement": [{"@id": "pkg-1"}],
            "memberElement": {"@id": "pkg-1"},
        },
        {"@id": "ns-2", "@type": "Namespace", "qualifiedName": "beta.sysml"},
    ]

    documents = _split_root_namespace_documents(data)

    assert [name for name, _ in documents] == ["alpha.sysml", "beta.sysml"]
    assert [element["@id"] for element in json.loads(documents[0][1])] == ["ns-1", "rel-1", "pkg-1"]
    assert [element["@id"] for element in json.loads(documents[1][1])] == ["ns-2"]


def test_split_root_namespace_documents_falls_back_to_position_for_sparse_elements():
    data = [
        {"@id": "ns-1", "@type": "Namespace", "qualifiedName": "alpha.sysml"},
        {"@id": "el-1", "@type": "Package", "declaredName": "Alpha"},
        {"@id": "ns-2", "@type": "Namespace", "qualifiedName": "beta.sysml"},
        {"@id": "el-2", "@type": "Package", "declaredName": "Beta"},
    ]

    documents = _split_root_namespace_documents(data)

    assert [name for name, _ in documents] == ["alpha.sysml", "beta.sysml"]
    assert [element["@id"] for element in json.loads(documents[0][1])] == ["ns-1", "el-1"]
    assert [element["@id"] for element in json.loads(documents[1][1])] == ["ns-2", "el-2"]


def test_split_root_namespace_documents_moves_root_to_front_within_document():
    data = [
        {"@id": "pkg-1", "@type": "Package", "declaredName": "Alpha"},
        {
            "@id": "rel-1",
            "@type": "OwningMembership",
            "owningRelatedElement": {"@id": "ns-1"},
            "ownedRelatedElement": [{"@id": "pkg-1"}],
            "memberElement": {"@id": "pkg-1"},
        },
        {"@id": "ns-1", "@type": "Namespace", "qualifiedName": "alpha.sysml"},
    ]

    documents = _split_root_namespace_documents(data)

    assert [name for name, _ in documents] == ["alpha.sysml"]
    assert [element["@id"] for element in json.loads(documents[0][1])] == ["ns-1", "rel-1", "pkg-1"]


def test_convert_json_to_sysml_textual_multi_namespace_returns_tuple_per_root():
    # Un-mocked bridge equivalent of the original engine-mocked test: build a
    # real two-root model, convert to JSON, and expect one (name, text) tuple
    # per root namespace in document order.
    from sysmlv2_flexo_bridge.core import convert_sysml_models_textual_to_json

    _, raw_json = convert_sysml_models_textual_to_json(
        [
            ("alpha.sysml", "package Alpha { part def A; }"),
            ("beta.sysml", "package Beta { part def B; }"),
        ]
    )

    results, warnings = convert_json_to_sysml_textual_multi_namespace(raw_json)

    assert [name for name, _ in results] == ["alpha.sysml", "beta.sysml"]
    assert "package Alpha" in results[0][1]
    assert "package Beta" in results[1][1]
    assert warnings == []


def test_find_root_namespaces_rejects_missing_root():
    with pytest.raises(ValueError, match="No root namespace found"):
        find_root_namespaces([{"@type": "PartDefinition"}])


def test_find_root_namespaces_accepts_null_owning_relationship():
    # Servers that emit the full key set (flexo-sysmlv2-rs) send the root with
    # "owningRelationship": null instead of omitting the key.
    data = [
        {"@id": "ns-1", "@type": "Namespace", "owningRelationship": None},
        {"@id": "ns-2", "@type": "Namespace", "owningRelationship": {"@id": "rel-1"}},
    ]
    assert [root["@id"] for _, root in find_root_namespaces(data)] == ["ns-1"]


def test_json_model_root_node_accepts_null_owning_relationship():
    from sysmlv2_flexo_bridge.model_walk import JsonModel

    model = JsonModel([
        {"@id": "ns-1", "@type": "Namespace", "owningRelationship": None},
        {"@id": "ns-2", "@type": "Namespace", "owningRelationship": {"@id": "rel-1"}},
    ])
    assert [ns.data["@id"] for ns in model.root_namespaces] == ["ns-1"]
    assert model.root_node.data["@id"] == "ns-1"
