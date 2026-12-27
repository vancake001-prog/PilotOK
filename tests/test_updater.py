"""Тесты updater.py: разбор checksums.txt, сравнение версий в is_package_installed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class TestParseChecksums(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # updater.py тянет colorama/requests — они нужны для импорта
        import updater
        cls.updater = updater

    def test_parses_standard_format(self):
        text = (
            "# sha256 sums\n"
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef  bot.py\n"
            "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210 *plbot/playerokbot.py\n"
        )
        result = self.updater._parse_checksums(text)
        self.assertEqual(len(result), 2)
        self.assertIn("bot.py", result)
        self.assertIn("plbot/playerokbot.py", result)

    def test_strips_leading_dot_slash(self):
        text = "ab" * 32 + "  ./settings.py\n"
        result = self.updater._parse_checksums(text)
        self.assertIn("settings.py", result)

    def test_ignores_garbage(self):
        text = "not-a-checksum-line\n# comment\n\ngarbage\n"
        self.assertEqual(self.updater._parse_checksums(text), {})

    def test_empty(self):
        self.assertEqual(self.updater._parse_checksums(""), {})


class TestVersionParsing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import core.utils as cu
        cls.cu = cu

    def test_missing_package_false(self):
        self.assertFalse(self.cu.is_package_installed("no-such-package-zz-123==1.0.0"))

    def test_installed_exact(self):
        # requests установлены в окружении тестов
        import importlib.metadata as im
        version = im.version("requests")
        self.assertTrue(self.cu.is_package_installed(f"requests=={version}"))

    def test_installed_wrong_version(self):
        self.assertFalse(self.cu.is_package_installed("requests==0.0.1"))

    def test_no_spec_installed(self):
        self.assertTrue(self.cu.is_package_installed("requests"))


if __name__ == "__main__":
    unittest.main()
