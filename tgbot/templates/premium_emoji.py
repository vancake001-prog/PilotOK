# -*- coding: utf-8 -*-
"""Премиум-эмодзи Telegram (паки NewsEmoji и tgmacicons).

pe(emoji) возвращает HTML <tg-emoji> с ID кастомной иконки из пака.
Если бот не имеет права слать премиум-эмодзи (нужен Fragment-юзернейм),
Telegram сам покажет обычный fallback-эмодзи, а при ошибке парсинга
хелпер throw_float_message один раз отключит их автоматически.
"""
import json
import os
import re

_IDS: dict = {}
try:
    with open(os.path.join(os.path.dirname(__file__), "premium_emoji_ids.json"),
              encoding="utf-8") as f:
        _raw = json.load(f)
    # Единый красочный стиль: NewsEmoji ВЫИГРЫВАЕТ при совпадении эмодзи
    # (tgmacicons — белые/монохромные, юзер просил «какие-то одни»).
    _merged: dict = {}
    for _pname, _pack in (_raw.get("packs") or {}).items():
        if _pname == "NewsEmoji":
            continue
        _merged.update({str(k).replace("\ufe0f", ""): v for k, v in (_pack.get("map") or {}).items()})
    _news = (_raw.get("packs") or {}).get("NewsEmoji") or {}
    _merged.update({str(k).replace("\ufe0f", ""): v for k, v in (_news.get("map") or {}).items()})
    _IDS = _merged or _raw.get("ids", {})
except Exception:
    _IDS = {}

_ENABLED = True

def enabled() -> bool:
    return _ENABLED and bool(_IDS)

def disable() -> None:
    global _ENABLED
    _ENABLED = False

def pe(emoji: str) -> str:
    """Эмодзи → премиум-иконка (HTML). Без ID в карте — обычный эмодзи."""
    if not enabled():
        return emoji
    eid = _IDS.get(emoji.replace("\ufe0f", ""))
    if not eid:
        return emoji
    return f'<tg-emoji emoji-id="{eid}">{emoji}</tg-emoji>'

def strip(text: str) -> str:
    """Убирает tg-emoji из HTML (для авто-retry без премиум-эмодзи)."""
    return re.sub(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", r"\1", text, flags=re.S)


def button_id(emoji: str) -> str | None:
    """ID кастомной иконки для icon_custom_emoji_id кнопки (None — иконки нет)."""
    if not enabled():
        return None
    return _IDS.get(str(emoji).replace("\ufe0f", ""))


# Алиасы (используются в templates/__init__.py и helpful.py)
pe_enabled = enabled
pe_disable = disable
pe_strip = strip
