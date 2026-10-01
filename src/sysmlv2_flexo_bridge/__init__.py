"""sysmlv2_flexo_bridge: the flexo_syside_lib public API over the sysmlv2 engine.

Drop-in implementation of the Apache-2.0 flexo_syside_lib surface, backed by
the in-house sysmlv2 toolkit through its native Python module (in-process,
no subprocess). Converts between SysML v2 textual notation and the Flexo
MMS interchange-JSON element format in both directions, and re-exports the
surrounding tooling: minimal→full JSON expansion, multi-root-namespace
handling, model-walk helpers, and `sysand` standard-library sync.

The commonly used entry points are importable from the package root (or
from :mod:`sysmlv2_flexo_bridge.api`); the Flexo HTTP committer/retriever
live in their own modules (:mod:`sysmlv2_flexo_bridge.committer` /
:mod:`sysmlv2_flexo_bridge.retriever`) because they need the optional
HTTP-client dependencies. Set ``SYSMLV2_LIB`` to a SysML v2
standard-library directory for library-name resolution and implied
relationships.
"""

from .api import (
    build_sysand_command,
    collect_installed_environment_models,
    collect_textual_models_from_directory,
    convert_json_to_sysml_textual,
    convert_json_to_sysml_textual_multi_namespace,
    convert_sysml_file_textual_to_json,
    convert_sysml_files_textual_to_json,
    convert_sysml_models_textual_to_json,
    convert_sysml_string_textual_to_json,
    deduplicate_model_filenames,
    derive_sysand_library_name,
    expand_minimal_json_to_full_json,
    expand_minimal_json_to_full_json_model,
    find_primary_model_file,
    is_safe_within_dir,
    find_root_namespaces,
    get_root_namespace_names,
    materialize_textual_models,
    normalize_sysand_clone_iri,
    find_partusage_by_definition,
    find_component_partusage,
    run_sysand,
    safe_model_filename,
    safe_path_segment,
    walk_ownership_tree,
)


# Tracks the flexo_syside_lib API version this bridge is a drop-in for.
__version__ = "0.4.0"

__all__ = [
    "build_sysand_command",
    "collect_installed_environment_models",
    "collect_textual_models_from_directory",
    "convert_json_to_sysml_textual",
    "convert_json_to_sysml_textual_multi_namespace",
    "convert_sysml_file_textual_to_json",
    "convert_sysml_files_textual_to_json",
    "convert_sysml_models_textual_to_json",
    "convert_sysml_string_textual_to_json",
    "deduplicate_model_filenames",
    "derive_sysand_library_name",
    "expand_minimal_json_to_full_json",
    "expand_minimal_json_to_full_json_model",
    "find_primary_model_file",
    "is_safe_within_dir",
    "find_root_namespaces",
    "get_root_namespace_names",
    "materialize_textual_models",
    "normalize_sysand_clone_iri",
    "find_partusage_by_definition",
    "find_component_partusage",
    "run_sysand",
    "safe_model_filename",
    "safe_path_segment",
    "walk_ownership_tree",
]
