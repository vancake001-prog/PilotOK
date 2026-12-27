# -*- coding: utf-8 -*-
"""
📓 Общий журнал действий плагинов PilotOK.

Простой файловый ring-buffer: bot_settings/activity_log.json (живые данные,
никуда не заливаются). Пишут плагины (доставка, напоминания, мониторинг,
здоровье), читает команда /logs и утренняя сводка. Ничего не падает: любая
ошибка записи глотается с предупреждением в лог.
"""
import json
import logging
import os
import threading
import time

logger = logging.getLogger("activity_log")

PATH = os.path.join("bot_settings", "activity_log.json")
CAP = 120
_lock = threading.Lock()


def log_action(plugin: str, text: str) -> None:
    """Добавить запись в журнал. Безопасно вызывать из любого потока."""
    try:
        with _lock:
            try:
                with open(PATH, encoding="utf-8") as f:
                    entries = json.load(f)
            except Exception:
                entries = []
            entries.append({"ts": time.time(), "plugin": str(plugin or "?"), "text": str(text or "")[:200]})
            entries = entries[-CAP:]
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            with open(PATH, "w", encoding="utf-8") as f:
                json.dump(entries, f, ensure_ascii=False)
    except Exception as e:
        logger.debug("Журнал действий не записан: %s", e)


def read(n: int = 20) -> list[dict]:
    """Последние n записей (свежие первыми)."""
    try:
        with open(PATH, encoding="utf-8") as f:
            entries = json.load(f)
    except Exception:
        return []
    return list(entries)[-n:][::-1]


def counts_for_date(date_key: str, from_ts: float, to_ts: float) -> dict[str, int]:
    """Сколько записей каждого плагина пришлось на интервал [from_ts, to_ts)."""
    try:
        with open(PATH, encoding="utf-8") as f:
            entries = json.load(f)
    except Exception:
        return {}
    out: dict[str, int] = {}
    for e in entries:
        ts = float(e.get("ts", 0) or 0)
        if from_ts <= ts < to_ts:
            out[e.get("plugin", "?")] = out.get(e.get("plugin", "?"), 0) + 1
    return out
