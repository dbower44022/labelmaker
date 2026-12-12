import json
import os
import tempfile
import unittest
from pathlib import Path

from labelmaker import config


class TestConfig(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = self._tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("XDG_CONFIG_HOME", None)
        else:
            os.environ["XDG_CONFIG_HOME"] = self._old
        self._tmp.cleanup()

    def test_missing_file_gives_defaults(self):
        self.assertEqual(config.load(), config.DEFAULTS)

    def test_round_trip(self):
        settings = dict(config.DEFAULTS, width_mm=24, copies=3, mirror=True)
        config.save(settings)
        self.assertEqual(config.load(), settings)

    def test_unknown_keys_are_dropped(self):
        config.save(dict(config.DEFAULTS, surprise="nope"))
        self.assertNotIn("surprise", config.load())
        stored = json.loads(Path(config.config_path()).read_text())
        self.assertNotIn("surprise", stored)

    def test_wrong_types_fall_back_to_defaults(self):
        path = Path(config.config_path())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"width_mm": "twelve", "copies": 4}))
        loaded = config.load()
        self.assertEqual(loaded["width_mm"], config.DEFAULTS["width_mm"])
        self.assertEqual(loaded["copies"], 4)

    def test_corrupt_file_does_not_raise(self):
        path = Path(config.config_path())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json")
        self.assertEqual(config.load(), config.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
