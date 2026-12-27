"""Тесты settings.py: атомарная запись, валидация конфига, восстановление битых файлов."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from settings import Settings, SettingsFile, _write_json_atomic, _backup_broken_file, get_json, set_json, validate_config, restore_config


class TestAtomicWrite(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self._tmp.name) / "cfg.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_write_and_read(self):
        _write_json_atomic(self.path, {"x": [1, 2, 3]})
        with open(self.path, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"x": [1, 2, 3]})

    def test_overwrite(self):
        _write_json_atomic(self.path, {"a": 1})
        _write_json_atomic(self.path, {"a": 2})
        with open(self.path, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"a": 2})

    def test_no_temp_files_left(self):
        _write_json_atomic(self.path, {"a": 1})
        leftovers = [p for p in Path(self._tmp.name).iterdir() if p.name != "cfg.json"]
        self.assertEqual(leftovers, [])

    def test_unicode(self):
        _write_json_atomic(self.path, {"т": "🔧"})
        raw = Path(self.path).read_text(encoding="utf-8")
        self.assertIn("🔧", raw)


class TestBrokenFileBackup(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self._tmp.name) / "broken.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_backup_created(self):
        Path(self.path).write_text("{битый json", encoding="utf-8")
        backup = _backup_broken_file(self.path)
        self.assertIsNotNone(backup)
        self.assertTrue(Path(backup).exists())
        self.assertEqual(Path(backup).read_text(encoding="utf-8"), "{битый json")

    def test_get_json_restores_default(self):
        Path(self.path).write_text("{{{", encoding="utf-8")
        result = get_json(self.path, {"default": True})
        self.assertEqual(result, {"default": True})


class TestValidateConfig(unittest.TestCase):
    def test_valid_structure_true(self):
        default = {"a": 1, "nested": {"b": 2}}
        config = {"a": 5, "nested": {"b": 7}}
        self.assertTrue(validate_config(config, default))

    def test_missing_key_false(self):
        default = {"a": 1, "nested": {"b": 2}}
        self.assertFalse(validate_config({"a": 1}, default))

    def test_wrong_type_false(self):
        default = {"a": {"b": 1}}
        self.assertFalse(validate_config({"a": "строка вместо словаря"}, default))

    def test_restore_config_fills_missing(self):
        default = {"keep": 1, "new": 2, "nested": {"x": 1}}
        config = {"keep": 5, "extra": "лишний"}
        result = restore_config(config, default)
        self.assertEqual(result["new"], 2)
        self.assertEqual(result["keep"], 5)
        self.assertEqual(result["nested"], {"x": 1})


class TestSettingsRegistry(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self._tmp.name) / "sf.json")
        self.files = [SettingsFile(name="testsf", path=self.path, need_restore=True, default={"n": 0})]

    def tearDown(self):
        self._tmp.cleanup()

    def test_roundtrip(self):
        data = Settings.get("testsf", data=self.files)
        self.assertEqual(data, {"n": 0})
        data["n"] = 42
        Settings.set("testsf", data, data=self.files)
        self.assertEqual(Settings.get("testsf", data=self.files), {"n": 42})

    def test_unknown_name_returns_none(self):
        self.assertIsNone(Settings.get("no_such_settings_xyz", data=self.files))

    def test_get_creates_file_with_default(self):
        Settings.get("testsf", data=self.files)
        self.assertTrue(Path(self.path).exists())


if __name__ == "__main__":
    unittest.main()
