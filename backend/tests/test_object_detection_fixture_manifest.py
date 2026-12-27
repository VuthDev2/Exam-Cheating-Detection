"""Validate RT-7C synthetic object-detection fixture manifest."""

import importlib.util
import unittest
from pathlib import Path

SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "benchmarks"
    / "validate_rt7c_fixtures.py"
)


def _load_validator():
    spec = importlib.util.spec_from_file_location(
        "validate_rt7c_fixtures", SCRIPT_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ObjectDetectionFixtureManifestTest(unittest.TestCase):
    def test_object_detection_fixture_manifest_is_valid(self):
        validator = _load_validator()
        self.assertEqual(validator.validate(), [])


if __name__ == "__main__":
    unittest.main()
