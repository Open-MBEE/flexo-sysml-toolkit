"""Pytest plugin: alias flexo_syside_lib -> sysmlv2_flexo_bridge (SFD-1760 AC#1)."""
import importlib
import sys

import sysmlv2_flexo_bridge

sys.modules["flexo_syside_lib"] = sysmlv2_flexo_bridge
for _name in (
    "api", "core", "core_multi_namespace", "expansion", "serde", "model_walk",
    "payload", "library_sync", "committer", "retriever", "config", "utils2", "_engine",
):
    try:
        sys.modules[f"flexo_syside_lib.{_name}"] = importlib.import_module(
            f"sysmlv2_flexo_bridge.{_name}"
        )
    except ImportError:
        # committer/retriever need sysmlv2_client; flexo_syside's own tests
        # inject sys.modules mocks before importing them, so defer to the
        # normal package-path import at test time.
        pass
