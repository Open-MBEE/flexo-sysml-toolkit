"""Standard-library synchronization helpers around the `sysand` CLI.

Mirrors flexo_syside_lib.library_sync: sanitizing library/model names into
filesystem-safe paths, assembling and running `sysand` commands, and
collecting or materializing textual models under a local install root so
they can serve as resolution context (`environment_models`) for the
conversion entry points.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Iterable, List, Optional


_MODEL_SUFFIXES = {".sysml", ".syml", ".kerml"}


def safe_path_segment(name: str, default: str = "project") -> str:
    """Sanitize a string into a single filesystem-safe path segment.

    Runs of characters that are unsafe in file names (``\\ / : * ? " < > |``)
    are replaced with ``-``, whitespace runs collapse to a single space, and
    leading/trailing dots and spaces are stripped.

    Args:
        name: Raw name to sanitize. ``None`` and non-strings are stringified.
        default: Fallback returned when sanitization leaves nothing.

    Returns:
        A non-empty path segment safe to use as a directory or file name.
    """
    cleaned = re.sub(r'[\\/:*?"<>|]+', "-", str(name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or default


def safe_model_filename(name: str, default_stem: str = "model") -> str:
    """Sanitize a name into a safe model file name with a model suffix.

    Only the basename of `name` is kept. A ``.sysml``, ``.syml``, or
    ``.kerml`` suffix is preserved (case-insensitively); any other suffix is
    replaced with ``.sysml``. The stem is sanitized via
    :func:`safe_path_segment`.

    Args:
        name: Raw file name or path; may be empty.
        default_stem: Stem used when `name` has no usable stem.

    Returns:
        A file name of the form ``<safe-stem><model-suffix>``.
    """
    raw_name = Path(str(name or "").strip()).name
    suffix = Path(raw_name).suffix
    if suffix.lower() not in _MODEL_SUFFIXES:
        suffix = ".sysml"
    stem = safe_path_segment(Path(raw_name).stem or default_stem, default_stem)
    return f"{stem}{suffix}"


def _safe_relative_model_path(name: str, default_stem: str) -> Path:
    candidate = Path(str(name or "").replace("\\", "/"))
    parts = [part for part in candidate.parts if part not in {"", ".", ".."}]
    if not parts:
        return Path(safe_model_filename("", default_stem))
    if len(parts) == 1:
        return Path(safe_model_filename(parts[0], default_stem))
    safe_parts = [safe_path_segment(part, "library") for part in parts[:-1]]
    safe_parts.append(safe_model_filename(parts[-1], default_stem))
    return Path(*safe_parts)


def deduplicate_model_filenames(models: Iterable[Dict[str, str]]) -> List[Dict[str, str]]:
    """Sanitize model names into unique relative paths, keeping text intact.

    Each model's ``name`` is normalized into a safe relative path (directory
    segments sanitized, file name forced to a model suffix; ``.`` and ``..``
    segments dropped). When two models normalize to the same path, later ones
    get a numeric suffix: ``model.sysml``, ``model-2.sysml``, ``model-3.sysml``…

    Args:
        models: Iterable of ``{"name": str, "text": str}`` dictionaries.
            Missing keys are treated as empty strings.

    Returns:
        A new list of ``{"name", "text"}`` dictionaries in input order, where
        every ``name`` is a unique POSIX-style relative path.
    """
    used: Dict[str, int] = {}
    normalized: List[Dict[str, str]] = []
    for index, model in enumerate(models):
        relative_path = _safe_relative_model_path(model.get("name", ""), f"model-{index + 1}")
        key = relative_path.as_posix()
        count = used.get(key, 0)
        used[key] = count + 1
        if count == 0:
            final_path = relative_path
        else:
            final_path = relative_path.with_name(
                f"{relative_path.stem}-{count + 1}{relative_path.suffix}"
            )
        normalized.append({"name": final_path.as_posix(), "text": str(model.get("text", ""))})
    return normalized


def derive_sysand_library_name(iri: str, explicit_name: str = "") -> str:
    """Derive a local directory name for a library cloned from an IRI.

    Args:
        iri: Library IRI (e.g. ``pkg:sysand/org/name`` or an HTTP URL). The
            name is taken from the last ``/``-segment, then the last
            ``:``-segment of that.
        explicit_name: When non-empty, used verbatim (sanitized) instead of
            deriving from the IRI.

    Returns:
        A filesystem-safe library directory name; ``"library"`` when neither
        input yields a usable name.
    """
    if explicit_name:
        return safe_path_segment(explicit_name, "library")
    tail = str(iri or "").rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].strip()
    return safe_path_segment(tail, "library")


def normalize_sysand_clone_iri(iri: str) -> str:
    """Normalize a user-supplied library reference into a sysand clone IRI.

    Values already carrying a scheme (``pkg:``, ``http://``, ``https://``)
    pass through unchanged. Bare ``org/name`` forms are prefixed with
    ``pkg:sysand/``. Anything else (including the empty string) is returned
    as-is after trimming.

    Args:
        iri: Raw library reference as typed by a user.

    Returns:
        The normalized IRI string.
    """
    value = str(iri or "").strip()
    if not value:
        return value
    if value.startswith(("pkg:", "http://", "https://")):
        return value
    if "/" in value:
        return f"pkg:sysand/{value}"
    return value


def build_sysand_command(
    executable: str,
    subcommand: List[str],
    *,
    config_file: str = "",
    no_config: bool = False,
    index_urls: Optional[List[str]] = None,
    default_index_urls: Optional[List[str]] = None,
    no_index: bool = False,
    include_std: bool = False,
) -> List[str]:
    """Assemble an argv list for invoking the `sysand` CLI.

    Args:
        executable: Path or name of the `sysand` binary.
        subcommand: Subcommand and its positional arguments, e.g.
            ``["clone", iri]``.
        config_file: Passed as ``--config-file``; ignored when `no_config`
            is set.
        no_config: Emit ``--no-config`` (takes precedence over
            `config_file`).
        index_urls: Emitted comma-joined as one ``--index`` option.
        default_index_urls: Emitted comma-joined as one ``--default-index``
            option.
        no_index: Emit ``--no-index``.
        include_std: Emit ``--include-std``.

    Returns:
        The full command as a list suitable for :func:`run_sysand` /
        ``subprocess.run``.
    """
    cmd = [executable]
    if no_config:
        cmd.append("--no-config")
    elif config_file:
        cmd.extend(["--config-file", config_file])
    cmd.extend(subcommand)
    if index_urls:
        cmd.extend(["--index", ",".join(index_urls)])
    if default_index_urls:
        cmd.extend(["--default-index", ",".join(default_index_urls)])
    if no_index:
        cmd.append("--no-index")
    if include_std:
        cmd.append("--include-std")
    return cmd


def run_sysand(
    cmd: List[str],
    *,
    cwd: Path,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    """Run a `sysand` command, capturing its output.

    The subprocess inherits the current environment with `env` overlaid
    (entries whose value is ``None`` are skipped). The command is NOT
    checked: a non-zero exit is reported through the returned object, not
    raised.

    Args:
        cmd: Full argv, typically from :func:`build_sysand_command`.
        cwd: Working directory for the subprocess.
        env: Extra environment variables to overlay; values are
            stringified.

    Returns:
        The completed process with `returncode`, `stdout`, and `stderr`
        (text mode).
    """
    run_env = dict(**env) if env else {}
    base_env = {}
    try:
        import os

        base_env = os.environ.copy()
    except Exception:
        base_env = {}
    base_env.update({k: str(v) for k, v in run_env.items() if v is not None})
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )


def is_safe_within_dir(root: Path, target: Path) -> bool:
    """Report whether `target` resolves to a path inside `root`.

    Both paths are fully resolved (symlinks followed) before comparison, so
    this is a guard against path traversal when deleting or writing under a
    managed directory.

    Args:
        root: Directory that must contain the target.
        target: Path to check.

    Returns:
        True when the resolved target is `root` itself or below it; False
        otherwise (including when resolution fails).
    """
    try:
        target.resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


def find_primary_model_file(library_dir: Path) -> Optional[Path]:
    """Pick the primary textual model file of a library directory.

    Searches recursively for ``*.sysml``, ``*.syml``, and ``*.kerml`` files,
    excluding anything under a ``.sysand`` directory, and returns the first
    in lexicographic path order — a deterministic choice, not a semantic
    one.

    Args:
        library_dir: Root of the library checkout to search.

    Returns:
        The chosen file path, or ``None`` when the directory holds no model
        files.
    """
    candidates: List[Path] = []
    for pattern in ("*.sysml", "*.syml", "*.kerml"):
        candidates.extend(
            path
            for path in library_dir.rglob(pattern)
            if ".sysand" not in path.parts
        )
    if not candidates:
        return None
    return sorted(candidates)[0]


def collect_textual_models_from_directory(library_dir: Path) -> List[Dict[str, str]]:
    """Read every textual model file under a library directory.

    Recursively collects ``*.sysml``, ``*.syml``, and ``*.kerml`` files
    (skipping ``.sysand`` directories), grouped by suffix in that order and
    path-sorted within each group.

    Args:
        library_dir: Root of the library checkout to read.

    Returns:
        A list of ``{"name": str, "text": str}`` dictionaries where ``name``
        is the file's POSIX-style path relative to `library_dir` and
        ``text`` is its UTF-8 content.
    """
    models: List[Dict[str, str]] = []
    for pattern in ("*.sysml", "*.syml", "*.kerml"):
        for path in sorted(
            candidate
            for candidate in library_dir.rglob(pattern)
            if ".sysand" not in candidate.parts
        ):
            models.append(
                {
                    "name": path.relative_to(library_dir).as_posix(),
                    "text": path.read_text(encoding="utf-8"),
                }
            )
    return models


def collect_installed_environment_models(install_root: Path) -> List[tuple[str, str]]:
    """Gather all installed libraries' models as (name, text) pairs.

    Walks each non-hidden immediate subdirectory of `install_root` (one per
    installed library, as laid out by :func:`materialize_textual_models`)
    and collects its textual models. The result is shaped for the
    ``environment_models`` parameter of
    :func:`~sysmlv2_flexo_bridge.serde.convert_sysml_models_textual_to_json`.

    Args:
        install_root: Directory containing one subdirectory per installed
            library. A missing directory yields an empty list.

    Returns:
        ``(name, text)`` tuples where ``name`` is
        ``<library-dir>/<relative-model-path>`` in POSIX form.
    """
    models: List[tuple[str, str]] = []
    if not install_root.exists():
        return models
    for library_dir in sorted(path for path in install_root.iterdir() if path.is_dir()):
        if library_dir.name.startswith("."):
            continue
        for model in collect_textual_models_from_directory(library_dir):
            rel_name = Path(library_dir.name) / Path(model["name"])
            models.append((rel_name.as_posix(), model["text"]))
    return models


def materialize_textual_models(
    install_root: Path,
    library_name: str,
    models: Iterable[Dict[str, str]],
    *,
    clear_existing: bool = True,
) -> Dict[str, object]:
    """Write a library's textual models to disk under an install root.

    The library lands in ``install_root/<sanitized library_name>/``; model
    names are sanitized and de-duplicated via
    :func:`deduplicate_model_filenames`, and parent directories are created
    as needed.

    Args:
        install_root: Directory that holds installed libraries.
        library_name: Library name; sanitized into the directory name.
        models: Iterable of ``{"name": str, "text": str}`` dictionaries,
            e.g. from :func:`collect_textual_models_from_directory`.
        clear_existing: When True (default), an existing library directory
            is deleted before writing, giving an exact mirror of `models`.

    Returns:
        A dictionary with:
            - ``library_name``: the sanitized name actually used
            - ``library_dir``: the library directory `Path`
            - ``file_paths``: written file `Path`s in input order
            - ``primary_path``: the first written file, or ``None``

    Raises:
        ValueError: If the existing directory to clear would resolve
            outside `install_root` (path-traversal guard).
    """
    normalized_name = safe_path_segment(library_name, "library")
    library_dir = install_root / normalized_name

    if clear_existing and library_dir.exists():
        if not is_safe_within_dir(install_root, library_dir):
            raise ValueError(f"Refusing to replace path outside root: {library_dir}")
        shutil.rmtree(library_dir)

    library_dir.mkdir(parents=True, exist_ok=True)

    file_paths: List[Path] = []
    normalized_models = deduplicate_model_filenames(models)
    for model in normalized_models:
        relative_path = Path(model["name"])
        target_path = library_dir / relative_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(model["text"], encoding="utf-8")
        file_paths.append(target_path)

    primary_path = file_paths[0] if file_paths else None
    return {
        "library_name": normalized_name,
        "library_dir": library_dir,
        "file_paths": file_paths,
        "primary_path": primary_path,
    }
