# -*- coding: utf-8 -*-
"""
🌅 Плагин «Сводка дня и журнал» для PilotOK v1.0.

1. ☀️ УТРЕННЯЯ СВОДКА (каждый день в заданный час): что произошло за вчера —
   доставки подарков, ошибки, напоминания, активность плагинов, сделки,
   которые ждут действий. Одно rich-сообщение вместо блуждания по чатам.

2. 📓 ЖУРНАЛ /logs: последние действия всех плагинов (доставка, напоминания,
   мониторинг, здоровье) — кто, что и когда.
"""
import asyncio
import html
import json
import logging
import os
import random
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from playerokapi.enums import ItemDealDirections, ItemDealStatuses

from tgbot import activity_log
from tgbot import rich_messages as rm
from tgbot.templates.menu import _ib

PREFIX = "digest"
VERSION = "1.0.0"
NAME = "Сводка дня и журнал"
DESCRIPTION = (
    "Утренняя сводка: доставки, напоминания, сделки в ожидании, активность "
    "плагинов. Плюс журнал действий /logs."
)
AUTHORS = "PilotOK"
LINKS = "https://t.me/back1ln"

CONFIG_PATH = os.path.join("bot_settings", "plugin_digest.json")
DEFAULT_CONFIG = {
    "enabled": True,
    "hour": 9,          # час сводки (0–23)
}
HOUR_MIN, HOUR_MAX = 0, 23

logger = logging.getLogger(f"plugin.{PREFIX}")

_PLUGIN_EMOJI = {
    "autoreview": "🎁",
    "remind": "🔔",
    "monitor": "📉",
    "health": "🩺",
}


def _config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            stored = json.load(f)
    except Exception:
        stored = {}
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in (stored or {}).items() if k in DEFAULT_CONFIG})
    return cfg


def _save_config(cfg: dict) -> None:
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Не удалось сохранить конфиг: %s", e)


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def seconds_until_run(cfg: dict, now: datetime | None = None) -> float:
    """Сколько секунд ждать до следующей сводки (чистая функция для тестов)."""
    now = now or datetime.now()
    target = now.replace(hour=int(cfg.get("hour", 9) or 9), minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return max((target - now).total_seconds(), 1) + random.randint(0, 30)


def _yesterday_window(now: datetime | None = None) -> tuple[str, float, float]:
    """(ключ_вчера, from_ts, to_ts) для подсчёта «за вчера»."""
    now = now or datetime.now()
    y = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    t = y + timedelta(days=1)
    return y.strftime("%Y-%m-%d"), y.timestamp(), t.timestamp()


def _deals_waiting_sync(plbot) -> tuple[str, str]:
    """(оплачено_ждёт_отправки, отправлено_ждёт_подтверждения) — продажи."""
    account = getattr(plbot, "account", None)
    if account is None:
        return ("—", "—")
    my_id = str(getattr(account, "id", "") or "")
    counts = {"PAID": 0, "SENT": 0}
    try:
        for status in (ItemDealStatuses.PAID, ItemDealStatuses.SENT):
            cursor = None
            for _page in range(2):
                page = account.get_deals(count=24, statuses=[status], direction=ItemDealDirections.OUT, after_cursor=cursor)
                deals = list(getattr(page, "deals", []) or [])
                counts[status.name] += sum(
                    1 for d in deals
                    if str(getattr(getattr(d, "user", None), "id", "") or "") != my_id
                )
                page_info = getattr(page, "page_info", None)
                cursor = getattr(page_info, "end_cursor", None) if page_info else None
                if not cursor or not getattr(page_info, "has_next_page", False) or not deals:
                    break
    except Exception as e:
        logger.debug("Счёт сделок не удался: %s", e)
    return (f"≈{counts['PAID']}", f"≈{counts['SENT']}")


def build_digest_rows(cfg: dict, plbot=None, now: datetime | None = None) -> tuple[list, list[str]]:
    """Строки-таблицы и примечания для сводки (без отправки)."""
    day_key, from_ts, to_ts = _yesterday_window(now)
    rows = []
    notes = []

    auto = _read_json(os.path.join("bot_settings", "plugin_autoreview.json"))
    day_stats = (auto.get("stats_daily") or {}).get(day_key) or {}
    rows.append(["🎁 Доставлено вчера", str(day_stats.get("delivered", 0) or 0)])
    if day_stats.get("failed"):
        rows.append(["⚠️ Ошибок доставки", str(day_stats.get("failed"))])
        notes.append("Провальные доставки: отчёты в чате с кнопкой 🔁 Повторить.")

    remind_cfg = _read_json(os.path.join("bot_settings", "plugin_remind.json"))
    log = remind_cfg.get("reminder_log") or {}
    reminders_yesterday = sum(
        1 for e in log.values() if from_ts <= float(e.get("last", 0) or 0) < to_ts
    )
    rows.append(["🔔 Напоминаний вчера", str(reminders_yesterday)])

    counts = activity_log.counts_for_date(day_key, from_ts, to_ts)
    total_actions = sum(counts.values())
    rows.append(["📓 Действий плагинов", str(total_actions)])

    if plbot is not None and getattr(plbot, "is_connected", False):
        paid, sent = _deals_waiting_sync(plbot)
        rows.append(["💰 Оплачены, ждут отправки", paid])
        rows.append(["📬 Отправлены, ждут подтверждения", sent])

    try:
        from tgbot.templates.stats import cached_balance
        balance = cached_balance()
        if balance:
            rows.append(["💳 Баланс", str(balance)])
    except Exception:
        pass
    return rows, notes


async def _send_to_owners(rich_html: str, plain: str) -> None:
    from settings import Settings as _sett
    users = ((_sett.get("config") or {}).get("telegram", {}).get("bot", {}) or {}).get("signed_users", [])
    from tgbot.telegrambot import get_telegram_bot
    tg_bot = get_telegram_bot()
    if tg_bot is None:
        logger.warning("Telegram-бот недоступен — сводка не отправлена")
        return
    for uid in users:
        await rm.send_rich_or_plain(tg_bot.bot, uid, rich_html, plain)


async def send_digest(plbot=None, now: datetime | None = None) -> bool:
    """Собрать и отправить сводку. Возвращает True, если отправлена."""
    cfg = _config()
    rows, notes = build_digest_rows(cfg, plbot, now)
    day_key, _f, _t = _yesterday_window(now)
    title = f"☀️ Сводка за {day_key}"
    sub = ["Доброе утро! Вот что произошло, пока ты спал 🌙"]
    rich_html = rm.rich_doc([f"<b>{title}</b>"] + sub, rm.table_fragment(rows))
    plain = f"<b>{title}</b>\n" + sub[0] + "\n" + rm.plain_table(rows)
    for n in notes:
        rich_html += f"<p>{n}</p>"
        plain += "\n" + n
    plain += "\n<i>Сводка приходит каждый день. Настройки: /digest</i>"
    await _send_to_owners(rich_html, plain)
    activity_log.log_action("digest", "утренняя сводка отправлена")
    return True


async def _digest_loop():
    logger.info("Цикл сводки запущен")
    while True:
        try:
            cfg = _config()
            wait = seconds_until_run(cfg) if cfg.get("enabled") else 600
            await asyncio.sleep(wait)
            cfg = _config()
            if not cfg.get("enabled"):
                continue
            plbot = None
            try:
                from plbot.playerokbot import get_playerok_bot
                plbot = get_playerok_bot()
            except Exception:
                plbot = None
            await send_digest(plbot)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Ошибка цикла сводки: %s", e)
            await asyncio.sleep(300)


async def on_post_init(*args):
    asyncio.create_task(_digest_loop())


router = Router()


def _screen_text(cfg) -> str:
    hour = int(cfg.get("hour", 9) or 9)
    status = "🟢 включена" if cfg.get("enabled") else "🔴 выключена"
    return (
        "🌅 <b>Сводка дня</b>\n\n"
        f"статус: <b>{status}</b>\n"
        f"время: <b>{hour:02d}:00</b> каждый день\n\n"
        "В сводке: доставки подарков за вчера, ошибки, напоминания, "
        "сделки в ожидании, активность плагинов и баланс.\n"
        "📓 Журнал всех действий: /logs"
    )


def _screen_kb(cfg) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib(("🟢 Включена" if cfg.get("enabled") else "🔴 Выключена"), "digest_toggle", "☀️")],
        [_ib(f"⏰ Час: {int(cfg.get('hour', 9) or 9):02d}", "digest_hour")],
    ])


class DigestStates(StatesGroup):
    waiting_for_hour = State()


@router.message(Command("digest"))
async def cmd_digest(message: Message, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    await message.reply(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "digest_toggle")
async def cb_toggle(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["enabled"] = not bool(cfg.get("enabled"))
    _save_config(cfg)
    await callback.answer("Сводка: " + ("🟢" if cfg["enabled"] else "🔴"))
    try:
        await callback.message.edit_text(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        pass


@router.callback_query(F.data == "digest_hour")
async def cb_hour(callback: CallbackQuery, state: FSMContext):
    await state.set_state(DigestStates.waiting_for_hour)
    await callback.message.answer(f"⏰ Во сколько присылать сводку? Час 0–{HOUR_MAX} (например 9).")
    await callback.answer()


@router.message(DigestStates.waiting_for_hour, F.text)
async def msg_hour(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not HOUR_MIN <= int(raw) <= HOUR_MAX:
        await message.reply(f"❌ Число {HOUR_MIN}–{HOUR_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["hour"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Сводка будет приходить в {int(raw):02d}:00")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.message(Command("logs"))
async def cmd_logs(message: Message, state: FSMContext):
    """📓 Журнал действий плагинов."""
    await state.set_state(None)
    entries = activity_log.read(20)
    if not entries:
        await message.reply("📓 Журнал пуст — плагины пока ничего не делали.")
        return
    lines = []
    for e in entries:
        ts = datetime.fromtimestamp(float(e.get("ts", 0) or 0))
        plugin = str(e.get("plugin", "?"))
        emoji = _PLUGIN_EMOJI.get(plugin, "•")
        lines.append(f"{emoji} {ts:%H:%M} — {e.get('text', '')}")
    rich_html = rm.rich_doc(
        ["<b>📓 Журнал действий</b>", "Последние " + str(len(lines))],
        "",
    )
    for line in lines:
        rich_html += f"<p>{rm.esc(line)}</p>"
    plain = "<b>📓 Журнал действий</b>\n" + "\n".join(lines)
    await rm.send_rich_or_plain(message.bot, message.chat.id, rich_html, plain)


BOT_EVENT_HANDLERS = {"POST_INIT": [on_post_init]}
PLAYEROK_EVENT_HANDLERS = {}
TELEGRAM_BOT_ROUTERS = [router]
BOT_COMMANDS = [
    {"command": "digest", "description": "Настройки утренней сводки"},
    {"command": "logs", "description": "Журнал действий плагинов"},
]
