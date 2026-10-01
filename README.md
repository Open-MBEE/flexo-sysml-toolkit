# flexo-sysml-toolkit

Implementation of the `flexo_syside_lib` public API (Apache-2.0) backed
by [`sysml-toolkit`](https://github.com/Open-MBEE/sysml-toolkit)
toolkit through its native Python module (in-process, no subprocess).

Converts between SysML v2 textual notation and the Flexo MMS JSON element
format in both directions, plus the surrounding tooling flexo_syside
provided: HTTP committer/retriever for the `flexo-mms-sysmlv2` service,
standard-library sync via `sysand`, minimal→full JSON expansion,
multi-root-namespace splitting, and model-walk/expression helpers.

## Switching from flexo_syside

```diff
-from flexo_syside_lib.api import convert_sysml_file_textual_to_json
+from sysmlv2_flexo_bridge.api import convert_sysml_file_textual_to_json
```

The public API surface (names, signatures, return shapes) mirrors
`flexo_syside_lib` 0.4.0. One deliberate deviation: functions that returned
an engine model object (e.g. the second element of
`convert_json_to_sysml_textual`'s result) return a `JsonModel` — a light
wrapper over the interchange JSON with the walk helpers
(`walk_ownership_tree`, `find_partusage_by_definition`, …) reimplemented on
top. Code that reached into engine internals (`model.document.root_node`)
needs adjusting; code that used the library helpers does not.

## Requirements

- Python ≥ 3.10
- the `toolkit` Python module (≥ 0.5.2), an abi3 wheel built from the
  toolkit at the `v0.5.2` release tag (or later): `pip install maturin &&
  maturin build --release` in `<sysmlv2>/crates/sysmlv2-py`, then
  `pip install` the wheel
- a SysML v2 standard-library directory, e.g. `sysml.library/` from the OMG
  SysML-v2-Release checkout: set `SYSMLV2_LIB`
- for the committer/retriever only: `requests` and
  [sysmlv2-python-client](https://github.com/Open-MBEE/sysmlv2-python-client)
  (see `requirements.txt`)

| Env var | Meaning |
|---|---|
| `SYSMLV2_LIB` | Standard-library directory for reference resolution |

`environment_models` (in-memory resolution context) are staged into a
temporary library directory beside a symlink to the standard library, since
the engine resolves against a single library root.

## Testing

```sh
SYSMLV2_LIB=… python -m pytest
```

The suite is flexo_syside's, ported and **un-mocked**: every test exercises
the real engine (the seven engine-mock tests were replaced by
`tests/test_unmocked_conversions.py`). The conftest fails fast when the
module or the standard library is missing.

## License

Apache-2.0 (see `LICENSE`). Portions of this package — in particular the
committer, retriever, library-sync, and payload helpers, the test suite,
and the example notebooks — are derived from the Open-MBEE `flexo_syside`
project, © its contributors, also licensed Apache-2.0.
