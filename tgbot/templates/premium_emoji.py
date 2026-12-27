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

STYLE_PACKS = {
    "NewsEmoji": "https://t.me/addemoji/NewsEmoji",
    "tgmacicons": "https://t.me/addemoji/tgmacicons",
    "TgAndroidIcons": "https://t.me/addemoji/TgAndroidIcons",
    "iconemoji1": "https://t.me/addemoji/iconemoji1",
    "GiftNews_icons": "https://t.me/addemoji/GiftNews_icons",
}

_ACTIVE_STYLE = "NewsEmoji"
_RAW_PACKS: dict = {}
_IDS: dict = {}


def _rebuild_ids(style: str) -> None:
    global _IDS, _ACTIVE_STYLE
    _ACTIVE_STYLE = style if style in STYLE_PACKS else "NewsEmoji"
    pack = (_RAW_PACKS.get(_ACTIVE_STYLE) or {}).get("map") or {}
    if pack:
        _IDS = {str(k).replace("\ufe0f", ""): v for k, v in pack.items()}
    else:
        merged: dict = {}
        for _pname, _pack in _RAW_PACKS.items():
            if _pname == "NewsEmoji":
                continue
            merged.update({str(k).replace("\ufe0f", ""): v for k, v in (_pack.get("map") or {}).items()})
        _news = _RAW_PACKS.get("NewsEmoji") or {}
        merged.update({str(k).replace("\ufe0f", ""): v for k, v in (_news.get("map") or {}).items()})
        _IDS = merged


_STYLE_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "storage",
    "emoji_style.txt",
)


def _load_saved_style() -> str:
    env_style = os.getenv("PILOTOK_EMOJI_STYLE", "").strip()
    if env_style in STYLE_PACKS:
        return env_style
    try:
        saved = open(_STYLE_FILE, encoding="utf-8").read().strip()
        if saved in STYLE_PACKS:
            return saved
    except Exception:
        pass
    return "NewsEmoji"


def get_style() -> str:
    return _ACTIVE_STYLE


def set_style(style: str) -> str:
    _rebuild_ids(style)
    try:
        os.makedirs(os.path.dirname(_STYLE_FILE), exist_ok=True)
        with open(_STYLE_FILE, "w", encoding="utf-8") as f:
            f.write(_ACTIVE_STYLE)
    except Exception:
        pass
    return _ACTIVE_STYLE


try:
    with open(os.path.join(os.path.dirname(__file__), "premium_emoji_ids.json"),
              encoding="utf-8") as f:
        _raw = json.load(f)
    _RAW_PACKS = _raw.get("packs") or {}
    _rebuild_ids(_load_saved_style())
    if not _IDS:
        _IDS = _raw.get("ids", {})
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
