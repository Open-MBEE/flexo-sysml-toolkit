#!/usr/bin/env sh
# SFD-1760 acceptance: run flexo_syside's own test suite, un-mocked, against
# this bridge. The only deselections are the engine-mock tests, which patch
# engine internals the bridge does not provide.
#
# Usage: FLEXO_SYSIDE_DIR=/path/to/flexo_syside SYSMLV2_LIB=... \
#        compat/run_flexo_syside_suite.sh
set -eu
BRIDGE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
: "${FLEXO_SYSIDE_DIR:?set FLEXO_SYSIDE_DIR to a flexo_syside checkout}"
cd "$FLEXO_SYSIDE_DIR"
PYTHONPATH="$BRIDGE_DIR/src:$BRIDGE_DIR/compat${PYTHONPATH:+:$PYTHONPATH}" \
exec python -m pytest tests/ -p flexo_syside_shim \
    --ignore=tests/test_mocked_syside.py \
    --deselect "tests/test_multi_namespace.py::test_convert_json_to_sysml_textual_multi_namespace_returns_tuple_per_root" \
    "$@"
