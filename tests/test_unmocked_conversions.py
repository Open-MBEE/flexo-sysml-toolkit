"""Un-mocked replacements for flexo_syside's test_mocked_syside.py.

The original file exercised the conversion entry points against a mocked
engine. The bridge has no engine to mock — every behavior the mocks
asserted is verified here against the real sysmlv2 engine.
"""
import json
import os
import tempfile

from sysmlv2_flexo_bridge.core import (
    convert_sysml_file_textual_to_json,
    convert_sysml_files_textual_to_json,
    convert_sysml_models_textual_to_json,
    convert_sysml_string_textual_to_json,
    expand_minimal_json_to_full_json,
)

SAMPLE_SYSML = """
package TestPackage {
    part def Component {
        attribute name: String;
    }
}
"""


def test_convert_sysml_string_to_json():
    payload, json_string = convert_sysml_string_textual_to_json(SAMPLE_SYSML)

    assert isinstance(payload, list)
    assert len(payload) > 0
    assert {"payload", "identity"} <= set(payload[0].keys())
    parsed_json = json.loads(json_string)
    assert isinstance(parsed_json, list)
    assert len(parsed_json) > 0


def test_convert_sysml_file_to_json_names_root_after_file():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sysml", delete=False) as f:
        f.write(SAMPLE_SYSML)
        temp_file = f.name

    try:
        payload, json_string = convert_sysml_file_textual_to_json(temp_file)
        parsed_json = json.loads(json_string)
        root_namespaces = [
            element
            for element in parsed_json
            if element["@type"] == "Namespace" and "owningRelationship" not in element
        ]
        assert isinstance(payload, list)
        assert root_namespaces[0]["qualifiedName"] == os.path.basename(temp_file)
    finally:
        os.unlink(temp_file)


def test_convert_sysml_files_to_json_orders_documents(tmp_path):
    alpha = tmp_path / "alpha.sysml"
    beta = tmp_path / "beta.sysml"
    alpha.write_text("package Alpha { part def A; }", encoding="utf-8")
    beta.write_text("package Beta { part def B; }", encoding="utf-8")

    payload, json_string = convert_sysml_files_textual_to_json([alpha, beta])

    parsed_json = json.loads(json_string)
    assert [
        element["qualifiedName"]
        for element in parsed_json
        if element["@type"] == "Namespace" and "owningRelationship" not in element
    ] == ["alpha.sysml", "beta.sysml"]
    assert isinstance(payload, list)
    assert len(payload) == len(parsed_json)
    # documents appear in input order: Alpha's package before Beta's
    names = [element.get("declaredName") for element in parsed_json]
    assert names.index("Alpha") < names.index("Beta")


def test_convert_sysml_models_to_json_uses_environment_models():
    # The main model references a definition that only resolves through the
    # staged environment library.
    payload, json_string = convert_sysml_models_textual_to_json(
        [("main.sysml", "package Main { import Lib::*; part w : Widget; }")],
        environment_models=[("lib.sysml", "package Lib { part def Widget; }")],
    )

    assert isinstance(payload, list)
    parsed_json = json.loads(json_string)
    roots = [
        element
        for element in parsed_json
        if element["@type"] == "Namespace" and "owningRelationship" not in element
    ]
    assert roots[0]["qualifiedName"] == "main.sysml"


def test_expand_minimal_json_to_full_json_from_raw_list_preserves_root_name():
    _, raw_json_min = convert_sysml_models_textual_to_json(
        [("alpha.sysml", "package Alpha { part def A; }")],
        minimal=True,
    )
    payload, json_string = expand_minimal_json_to_full_json(raw_json_min)

    parsed_json = json.loads(json_string)
    assert isinstance(payload, list)
    roots = [
        element
        for element in parsed_json
        if element["@type"] == "Namespace" and "owningRelationship" not in element
    ]
    assert roots[0]["qualifiedName"] == "alpha.sysml"


GEOMETRY_SYSML = """
package Geometry {
    part def Component {
        attribute tx;
        part children : Component[0..*];
    }
    part def Context {
        part geometryroot : Component {
            part hub :> children {
                attribute :>> tx = 1.5;
            }
        }
    }
}
"""

# Derived properties the walks read; a store may serve them as [] while
# keeping the ownedRelationship structure they derive from.
_WALK_DERIVED = ("ownedElement", "ownedMember", "ownedFeature", "feature",
                 "partDefinition", "definition", "type")


def test_walks_see_children_and_types_a_store_serves_empty():
    from sysmlv2_flexo_bridge.api import (
        convert_json_to_sysml_textual,
        find_component_partusage,
        find_partusage_by_definition,
    )

    payload, _ = convert_sysml_string_textual_to_json(GEOMETRY_SYSML)
    elements = [record["payload"] for record in payload]
    for element in elements:
        for key in _WALK_DERIVED:
            if key in element:
                element[key] = []
        if element["@type"] == "AttributeUsage" and not element.get("declaredName"):
            element["name"] = None

    (_, model), warnings = convert_json_to_sysml_textual(elements)
    root = model.document.root_node

    assert warnings == []
    geometryroot = find_partusage_by_definition(root, "Component", usage_name="geometryroot")
    assert geometryroot is not None
    hub = find_component_partusage(root)
    assert hub is not None and hub.name == "hub"
    assert [a.name for a in hub.owned_elements if a.element_type == "AttributeUsage"] == ["tx"]
