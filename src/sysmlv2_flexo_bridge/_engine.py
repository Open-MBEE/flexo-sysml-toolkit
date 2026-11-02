"""In-process engine over the `sysmlv2` Python module.

The bridge drives the in-house sysmlv2 toolkit through its native Python
binding for every parse, serialization, and evaluation — no subprocess,
no temp files. The module ships as an abi3 wheel (build with `maturin`
from the toolkit's `crates/sysmlv2-py`). The standard-library directory
(SYSMLV2_LIB) is optional but required for implied relationships and
library-name resolution, matching what the engine's bundled stdlib
provided in flexo_syside.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Sequence

MIN_MODULE_VERSION = (0, 5, 2)

_MODEL_SUFFIXES = {".sysml", ".kerml", ".syml"}

try:
    import sysmlv2 as _sysmlv2
except ImportError:  # surfaced lazily with a clear message
    _sysmlv2 = None


class SysmlV2EngineError(RuntimeError):
    """Raised when the sysmlv2 module fails or cannot be imported."""


def require_module() -> Any:
    if _sysmlv2 is None:
        raise SysmlV2EngineError(
            "sysmlv2 module not importable: install the sysmlv2 wheel "
            "(maturin build in the toolkit's crates/sysmlv2-py) into this "
            "environment"
        )
    return _sysmlv2


def check_version() -> tuple[int, ...]:
    module = require_module()
    raw = getattr(module, "__version__", "0.0.0")
    version = tuple(int(part) for part in raw.split("."))
    if version < MIN_MODULE_VERSION:
        raise SysmlV2EngineError(
            f"sysmlv2 module {raw} is older than required "
            f"{'.'.join(map(str, MIN_MODULE_VERSION))}"
        )
    return version


def stdlib_dir() -> str | None:
    lib = os.getenv("SYSMLV2_LIB")
    if lib and not Path(lib).is_dir():
        raise SysmlV2EngineError(f"SYSMLV2_LIB is not a directory: {lib}")
    return lib or None


def _session_from_sources(
    sources: Sequence[tuple[str, str]],
    lib: str | None,
) -> Any:
    module = require_module()
    try:
        session = module.Session.from_sources(list(sources))
    except (ValueError, RuntimeError) as exc:
        raise SysmlV2EngineError(f"sysmlv2 parse failed: {exc}") from exc
    lib = lib if lib is not None else stdlib_dir()
    if lib:
        try:
            session.load_library(lib)
        except (ValueError, RuntimeError) as exc:
            raise SysmlV2EngineError(f"sysmlv2 library load failed: {exc}") from exc
    return session


def convert_sources_to_json(
    sources: Sequence[tuple[str, str]],
    *,
    minimal: bool = False,
    lib: str | None = None,
) -> list[dict[str, Any]]:
    """Parse (name, text) sources into one model; return interchange elements.

    Full form is emitted with recovery annotations (recover_refs), which is
    what makes partial models round-trip losslessly: unresolved references
    keep their source spelling instead of degrading to '<unresolved>'.
    Compact form keeps {"@ref": name} inline and needs no recovery.
    """
    session = _session_from_sources(sources, lib)
    if minimal:
        out = session.to_compact_json()
    else:
        out = session.to_full_json(recover_refs=True)
    return json.loads(out)


def convert_json_to_text(
    elements_json: str,
    *,
    split: bool = False,
    lib: str | None = None,
    minimize_qualifications: bool = False,
) -> list[tuple[str, str]]:
    """Convert interchange JSON to textual notation.

    Flexo change-record wrapping ({payload, identity}) and ""-for-null are
    understood natively. The standard library (SYSMLV2_LIB unless `lib`
    overrides) names library element ids during the lift — library-typed
    payloads need it. With split=False the (possibly concatenated) text is
    returned as a single ("", text) pair; with split=True one (unit_name,
    text) pair per root namespace — unit names follow the root namespace
    names (Flexo convention), falling back to document-N.sysml for unnamed
    roots.

    With minimize_qualifications=True every reference is respelled with
    the shortest name that still resolves to the same element (the CLI's
    `convert --min-qual`), so a feature chain reads `a.b.c` instead of
    `$::P::a.$::P::a::b.c`. Declarations and element ids are untouched.
    """
    documents, _full = convert_json_to_text_and_full(
        elements_json,
        split=split,
        lib=lib,
        minimize_qualifications=minimize_qualifications,
        full=False,
    )
    return documents


def convert_json_to_text_and_full(
    elements_json: str,
    *,
    split: bool = False,
    lib: str | None = None,
    minimize_qualifications: bool = False,
    full: bool = True,
) -> tuple[list[tuple[str, str]], list[dict[str, Any]] | None]:
    """Like :func:`convert_json_to_text`, plus the engine's full form of the same lift.

    The full form carries every derived property (``ownedElement``,
    ``partDefinition``, the effective ``name`` of a redefinition, …) as the
    engine computes it from the model, whatever the payload carried. It is
    emitted before minimal qualification, from the one session the text
    comes from. ``None`` when `full` is false or the engine cannot emit it.
    """
    module = require_module()
    lib = lib if lib is not None else stdlib_dir()
    try:
        session = module.Session.from_interchange_json(elements_json, lib=lib)
    except (ValueError, RuntimeError) as exc:
        raise SysmlV2EngineError(f"sysmlv2 JSON lift failed: {exc}") from exc
    full_elements = None
    if full:
        try:
            full_elements = json.loads(session.to_full_json(recover_refs=False))
        except (ValueError, RuntimeError):
            full_elements = None
    if minimize_qualifications:
        try:
            session.minimize_qualifications()
        except (ValueError, RuntimeError) as exc:
            raise SysmlV2EngineError(
                f"sysmlv2 minimal-qualification pass failed: {exc}"
            ) from exc
    units = session.units()
    if not split:
        return [("", "\n".join(text for _index, _name, text in units))], full_elements
    return [(name, text) for _index, name, text in units], full_elements


def _render_value(value: Any) -> str:
    """Render an evaluated value the way the toolkit's report does."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, tuple) and len(value) == 2:  # quantity (magnitude, unit)
        magnitude, unit = value
        return f"{_render_value(magnitude)} [{unit}]"
    if isinstance(value, list):
        return "(" + ", ".join(_render_value(item) for item in value) + ")"
    return str(value)


def evaluate_attributes(
    sysml_text: str,
    *,
    lib: str | None = None,
) -> dict[str, str]:
    """Evaluate every attribute's declared value in a textual model.

    Returns rendered values keyed by qualified name AND simple name (later
    entries never overwrite earlier ones for the simple-name key).
    """
    session = _session_from_sources([("model.sysml", sysml_text)], lib)
    values: dict[str, str] = {}
    for element in session.elements_of_metaclass("AttributeUsage"):
        try:
            value = session.evaluate(element)
        except (ValueError, RuntimeError):
            continue  # undecided / no declared value
        rendered = _render_value(value)
        qualified = session.qualified_name(element)
        simple = session.name(element)
        if qualified:
            values[qualified] = rendered
        if simple:
            values.setdefault(simple, rendered)
    return values


def stage_environment_lib(
    environment_models: Sequence[tuple[str, str]] | None,
    staging_dir: str,
) -> str | None:
    """Stage environment models (and the standard library, if configured) into
    one directory usable as a library root.

    The engine resolves against a single library directory, so resolution
    context that flexo_syside passed as an in-memory engine environment is
    materialized on disk instead: standard library symlinked in, environment
    models written beside it.
    """
    if not environment_models:
        return None

    root = Path(staging_dir)
    std = stdlib_dir()
    if std:
        (root / "__stdlib__").symlink_to(Path(std).resolve(), target_is_directory=True)
    env_root = root / "__environment__"
    for name, text in environment_models:
        suffix = Path(name).suffix.lower()
        rel = Path(name) if suffix in _MODEL_SUFFIXES else Path(f"{name}.sysml")
        target = env_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return os.fspath(root)
