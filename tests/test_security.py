"""Тесты core/security.py: PBKDF2-хэши, обратная совместимость, определение формата."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class TestPasswordHashing(unittest.TestCase):
    def setUp(self):
        # Изолируем файл соли во временную директорию
        self._tmp = tempfile.TemporaryDirectory()
        self._old_salt_file = None
        import core.security as sec
        self.sec = sec
        self._old_salt_file = sec.SALT_FILE
        sec.SALT_FILE = os.path.join(self._tmp.name, ".salt")

    def tearDown(self):
        self.sec.SALT_FILE = self._old_salt_file
        self._tmp.cleanup()

    def test_hash_and_verify_roundtrip(self):
        h = self.sec.hash_password("МойСекрет123")
        self.assertTrue(h.startswith("pbkdf2_sha256$"))
        self.assertTrue(self.sec.verify_password("МойСекрет123", h))
        self.assertFalse(self.sec.verify_password("другойпароль", h))

    def test_hash_is_salted_per_call(self):
        # Два хэша одного пароля различаются (случайная соль)
        h1 = self.sec.hash_password("same")
        h2 = self.sec.hash_password("same")
        self.assertNotEqual(h1, h2)

    def test_needs_rehash_for_new_and_old_formats(self):
        self.assertFalse(self.sec.needs_rehash(self.sec.hash_password("x")))
        self.assertTrue(self.sec.needs_rehash("a" * 64))  # старый SHA-256
        self.assertTrue(self.sec.needs_rehash("plaintext"))

    def test_verify_legacy_sha256_hash(self):
        # Старый формат: одинарный SHA-256(соль + пароль), соль из SALT_FILE
        import hashlib
        salt = self.sec.get_or_create_salt()
        legacy_hash = hashlib.sha256(salt + b"oldpass").hexdigest()
        self.assertTrue(self.sec.verify_password("oldpass", legacy_hash))
        self.assertFalse(self.sec.verify_password("wrong", legacy_hash))
        self.assertTrue(self.sec.needs_rehash(legacy_hash))

    def test_is_password_hashed(self):
        self.assertTrue(self.sec.is_password_hashed("a" * 64))
        self.assertTrue(self.sec.is_password_hashed(self.sec.hash_password("x")))
        self.assertFalse(self.sec.is_password_hashed("short"))
        self.assertFalse(self.sec.is_password_hashed(""))
        self.assertFalse(self.sec.is_password_hashed("z" * 64))  # не hex

    def test_empty_values(self):
        self.assertEqual(self.sec.hash_password(""), "")
        self.assertFalse(self.sec.verify_password("", "x"))
        self.assertFalse(self.sec.verify_password("x", ""))
        self.assertFalse(self.sec.needs_rehash(""))


if __name__ == "__main__":
    unittest.main()
