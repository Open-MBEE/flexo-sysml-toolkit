"""Pytest configuration for sysmlv2_flexo_bridge tests.

No mocking: tests run against the real sysmlv2 engine (the native Python
module); the standard library is resolved via SYSMLV2_LIB.
"""
import pytest

from sysmlv2_flexo_bridge import _engine


@pytest.fixture(scope="session", autouse=True)
def require_sysmlv2_engine():
    """Fail fast with a clear message when the module or stdlib is not available."""
    try:
        _engine.check_version()
        if _engine.stdlib_dir() is None:
            pytest.exit(
                "SYSMLV2_LIB is not set: point it at a SysML v2 standard-library "
                "directory (e.g. <SysML-v2-Release>/sysml.library); without it "
                "implied-relationship and library-name tests fail confusingly",
                returncode=4,
            )
    except _engine.SysmlV2EngineError as exc:
        pytest.exit(f"sysmlv2 engine unavailable: {exc}", returncode=4)
    yield


@pytest.fixture
def sample_sysml_content():
    """Provide sample SysML content for testing."""
    return '''
package TestPackage {
    part def Component {
        attribute name: String;
        attribute value: Real;
    }

    part def System {
        part components: Component[0..*];
    }

    part def Context {
        part mainSystem: System;
    }
}
'''


@pytest.fixture
def sample_json_data():
    """Provide sample JSON data for testing."""
    return [
        {"@id": "ns1", "@type": "Namespace", "qualifiedName": "2020-01-01T00:00:00Z"},
        {"@id": "comp1", "@type": "Component", "name": "TestComponent"},
        {"@id": "sys1", "@type": "System", "components": [{"@id": "comp1"}]}
    ]
