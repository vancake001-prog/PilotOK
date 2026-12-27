# -*- coding: utf-8 -*-
"""💎 Лицензия PilotOK: подписка с кодами активации (офлайн, без сервера).

Модель:
· Первые 3 дня — бесплатный пробный период со всеми функциями.
· Навсегда бесплатно: меню, сделки, чаты, товары, статистика, уведомления, кошелёк.
· Premium (после пробного периода): авто-поднятие, авто-восстановление,
  авто-подтверждение, автоответ, пресеты.

Коды выдаёт владелец (@back1ln) скриптом tools/make_license.py:
    python tools/make_license.py 30   →  PILOT-030-XXXXXXXX
Покупатель платит криптой (кошельки в bot_settings/license.json),
пишет @back1ln, получает код и вводит его один раз в боте.
"""
import hashlib
import hmac
import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

import paths

LICENSE_FILE = Path(paths.BOT_DATA_DIR) / "subscriptions.json"
SETTINGS_FILE = Path(paths.BOT_SETTINGS_DIR) / "license.json"

# Подпись кодов: одинаковый секрет у вас с tools/make_license.py.
LICENSE_SECRET = b"pilotok-license-v1-c4f7a2e9"

TRIAL_DAYS = 3

# Контакты и кошельки по умолчанию (редактируются в bot_settings/license.json)
DEFAULT_LICENSE_SETTINGS = {
    "support": "@back1ln",
    "ton_wallet": "",
    "usdt_wallet": "",
    "prices": {
        "1 день": "≈1 USDT",
        "7 дней": "≈5 USDT",
        "30 дней": "≈12 USDT",
    },
}

_lock = threading.RLock()


# ── Настройки оплаты ────────────────────────────────────────────────────────
def load_license_settings() -> dict:
    """Настройки оплаты (support/кошельки/цены) из bot_settings/license.json."""
    data = dict(DEFAULT_LICENSE_SETTINGS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            stored = json.load(f)
        if isinstance(stored, dict):
            data.update({k: v for k, v in stored.items() if v})
    except Exception:
        pass
    return data


def save_license_settings(data: dict) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ── Состояние подписки ──────────────────────────────────────────────────────
def _state() -> dict:
    with _lock:
        try:
            with open(LICENSE_FILE, encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict):
                return state
        except Exception:
            pass
        # Первый запуск: пробный период
        state = {
            "until": (datetime.now() + timedelta(days=TRIAL_DAYS)).isoformat(),
            "code": "trial",
        }
        _write_state(state)
        return state


def _write_state(state: dict) -> None:
    LICENSE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = LICENSE_FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, LICENSE_FILE)


def _until_dt(state: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(state.get("until")))
    except Exception:
        return None


def ensure_started() -> None:
    """Создаёт пробный период при первом запуске бота."""
    _state()


def is_active() -> bool:
    """Подписка (или пробный период) ещё действует?"""
    dt = _until_dt(_state())
    return bool(dt and dt > datetime.now())


def remaining_days() -> int:
    dt = _until_dt(_state())
    if not dt:
        return 0
    return max(0, (dt - datetime.now()).days + (1 if (dt - datetime.now()).total_seconds() > 0 else 0))


def until_str() -> str:
    dt = _until_dt(_state())
    return dt.strftime("%d.%m.%Y %H:%M") if dt else "—"


def grant_days(days: int, code: str = "") -> None:
    """Добавляет дни к текущей подписке (или начинает новую)."""
    days = max(1, int(days))
    with _lock:
        state = _state()
        dt = _until_dt(state)
        base = dt if dt and dt > datetime.now() else datetime.now()
        state["until"] = (base + timedelta(days=days)).isoformat()
        if code:
            state["code"] = str(code)
        _write_state(state)


# ── Коды активации ──────────────────────────────────────────────────────────
def make_code(days: int, secret: bytes = LICENSE_SECRET) -> str:
    """Генерирует код: PILOT-030-XXXXXXXX (для владельца)."""
    days = max(1, min(int(days), 3650))
    sig = hmac.new(secret, str(days).encode(), hashlib.sha256).hexdigest()[:8].upper()
    return f"PILOT-{days:03d}-{sig}"


def apply_code(code: str) -> tuple[bool, str]:
    """Проверяет и применяет код. Возвращает (успех, сообщение)."""
    raw = str(code).strip().upper()
    parts = raw.replace(" ", "").split("-")
    if len(parts) != 3 or parts[0] != "PILOT" or not parts[1].isdigit():
        return False, "❌ Неверный формат кода. Пример: PILOT-030-1A2B3C4D"
    days = int(parts[1])
    if not 1 <= days <= 3650:
        return False, "❌ Некорректное количество дней в коде."
    expected = make_code(days)
    if not hmac.compare_digest(raw, expected):
        return False, "❌ Код не найден. Проверьте ввод или напишите @back1ln."
    grant_days(days, raw)
    return True, f"✅ Premium активирован на {days} дн. (до {until_str()})"
