"""
Модуль безопасности бота.
Хэширование паролей: PBKDF2-HMAC-SHA256 (200 000 итераций) со случайной солью.
Обратно совместим со старыми форматами: одинарный SHA-256 с солью из файла
и пароль в открытом виде (проверка открытым сравнением делает вызывающий код).
"""
import hashlib
import hmac
import secrets
import os

# Импорт путей из центрального модуля
import paths


# Файл с системной солью (используется только для проверки старых хэшей)
SALT_FILE = paths.SALT_FILE

# Количество итераций PBKDF2 для новых хэшей
PBKDF2_ITERATIONS = 200_000

# Префикс нового формата: pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>
_HASH_PREFIX = "pbkdf2_sha256"


def get_or_create_salt() -> bytes:
    """
    Получает или создаёт системную соль для старых хэшей.
    Соль хранится в отдельном файле и создаётся один раз.
    
    :return: соль в байтах
    """
    if os.path.exists(SALT_FILE):
        with open(SALT_FILE, "rb") as f:
            return f.read()
    
    # Создаём новую соль
    salt = secrets.token_bytes(32)
    
    # Убеждаемся что директория существует
    os.makedirs(os.path.dirname(SALT_FILE), exist_ok=True)
    
    with open(SALT_FILE, "wb") as f:
        f.write(salt)
    
    return salt


def hash_password(password: str) -> str:
    """
    Хэширует пароль с использованием PBKDF2-HMAC-SHA256 и случайной солью.
    Соль вплетена в результирующую строку, отдельный файл соли не нужен.

    :param password: пароль в открытом виде
    :return: строка формата pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>
    """
    if not password:
        return ""
    
    salt = secrets.token_bytes(32)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"{_HASH_PREFIX}${PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def _legacy_sha256_hex(password: str) -> str:
    """Старый формат: одна итерация SHA-256 с системной солью из файла."""
    salt = get_or_create_salt()
    return hashlib.sha256(salt + password.encode("utf-8")).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    """
    Проверяет соответствие пароля хэшу (новому PBKDF2 или старому SHA-256).

    :param password: пароль в открытом виде
    :param password_hash: сохранённый хэш пароля
    :return: True если пароль верный
    """
    if not password or not password_hash:
        return False
    
    password_hash = str(password_hash)
    
    if password_hash.startswith(_HASH_PREFIX + "$"):
        try:
            _, iterations_part, salt_hex, hash_hex = password_hash.split("$", 3)
            iterations = int(iterations_part)
            derived = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations
            )
            return hmac.compare_digest(derived.hex(), hash_hex)
        except (ValueError, TypeError):
            return False
    
    if is_password_hashed(password_hash):
        # Старый формат (64 hex-символа) — проверяем и предлагаем миграцию через needs_rehash()
        return hmac.compare_digest(_legacy_sha256_hex(password), password_hash)
    
    # Не хэш (открытый текст) — здесь не решаем
    return False


def needs_rehash(password_hash: str) -> bool:
    """
    True, если хэш сохранён в устаревшем формате и его стоит перехэшировать
    при следующем успешном входе.

    :param password_hash: сохранённый хэш пароля (или открытый текст)
    :return: True если формат устаревший
    """
    if not password_hash:
        return False
    return not str(password_hash).startswith(_HASH_PREFIX + "$")


def is_password_hashed(password_hash: str) -> bool:
    """
    Проверяет, является ли строка хэшем: новым PBKDF2-форматом
    или старым SHA-256 (64 hex-символа).
    
    :param password_hash: строка для проверки
    :return: True если это хэш
    """
    if not password_hash:
        return False
    
    password_hash = str(password_hash)
    
    if password_hash.startswith(_HASH_PREFIX + "$"):
        return True
    
    # Старый SHA-256 хэш = 64 hex символа
    if len(password_hash) != 64:
        return False
    
    try:
        int(password_hash, 16)
        return True
    except ValueError:
        return False
