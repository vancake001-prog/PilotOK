"""Тесты data.py: чтение/запись JSON, восстановление битых файлов."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data import get_json, set_json


class TestJsonHelpers(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_get_json_creates_default(self):
        path = str(Path(self.dir) / "sub" / "file.json")
        result = get_json(path, {"a": 1})
        self.assertEqual(result, {"a": 1})
        self.assertTrue(Path(path).exists())

    def test_get_json_reads_existing(self):
        path = str(Path(self.dir) / "file.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"b": [1, 2]}, f)
        self.assertEqual(get_json(path, {}), {"b": [1, 2]})

    def test_get_json_recovers_broken_file(self):
        path = str(Path(self.dir) / "broken.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write("{это не json")
        result = get_json(path, {"restored": True})
        self.assertEqual(result, {"restored": True})
        # Битый файл должен быть заменён дефолтом
        with open(path, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"restored": True})

    def test_set_json_roundtrip(self):
        path = str(Path(self.dir) / "data.json")
        set_json(path, {"key": "значение", "n": 5})
        self.assertEqual(get_json(path, None), {"key": "значение", "n": 5})

    def test_unicode_persisted(self):
        path = str(Path(self.dir) / "u.json")
        set_json(path, {"текст": "🔧 эмодзи"})
        raw = Path(path).read_text(encoding="utf-8")
        self.assertIn("🔧", raw)


class TestDataRegistry(unittest.TestCase):
    def test_get_unknown_name_returns_none(self):
        from data import Data
        self.assertIsNone(Data.get("no_such_data_file_xyz"))

    def test_set_unknown_name_does_not_raise(self):
        from data import Data
        Data.set("no_such_data_file_xyz", {"a": 1})  # не должно падать


if __name__ == "__main__":
    unittest.main()
