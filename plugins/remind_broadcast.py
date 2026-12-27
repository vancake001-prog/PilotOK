# -*- coding: utf-8 -*-
"""
🔔 Плагин «Напоминания и рассылка» для PilotOK v1.0.

Две заботы продавца — в одном плагине:

1. 🔔 НАПОМИНАНИЯ О НЕПОДТВЕРЖДЁННЫХ ЗАКАЗАХ.
   Фоновая проверка каждые ~30 минут: если сделка в статусе «Отправлен»
   (покупатель ещё не подтвердил получение) висит дольше N часов — плагин
   сам пишет покупателю в чат заказа вежливое напоминание (раз в сутки,
   максимум N раз на сделку, с паузами между отправками).

2. 📢 БЕЗОПАСНАЯ РАССЫЛКА ПО PLAYEROK.
   Пишешь текст → бот отправляет его во все активные чаты с паузами
   25–60 сек, дневным лимитом, кнопкой «Стоп» и отчётом-таблицей.
   Безопасно: плавные паузы и лимиты не выглядят как спам.

Все отчёты владельцу — красивыми Rich-таблицами Telegram.
"""
import asyncio
import html
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from playerokapi.enums import ChatStatuses, ChatTypes, ItemDealDirections, ItemDealStatuses
from playerokapi.listener.events import EventTypes

from tgbot import rich_messages as rm
from tgbot.templates.menu import _ib

# ── Мета плагина ─────────────────────────────────────────────────────────────
PREFIX = "remind"
VERSION = "1.0.0"
NAME = "Напоминания и рассылка"
DESCRIPTION = (
    "Напоминания покупателям о неподтверждённых заказах (каждый день, лимиты) "
    "и безопасная рассылка по чатам Playerok: паузы, дневной лимит, стоп-кнопка."
)
AUTHORS = "PilotOK"
LINKS = "https://t.me/back1ln"

CONFIG_PATH = os.path.join("bot_settings", "plugin_remind.json")
DEFAULT_CONFIG = {
    "reminders": False,           # 🔔 напоминания включены
    "remind_after_hours": 24,     # ждать до первого напоминания, ч
    "remind_every_days": 1,       # повторять раз в N дней
    "remind_max": 3,              # максимум напоминаний на сделку
    "remind_text": (
        "Привет, {buyer}! 📦 Заказ «{item}» уже у тебя — подтверди его, "
        "пожалуйста, и всё готово ❤️\nЕсли что-то не так — напиши здесь, решим вопрос."
    ),
    "scan_minutes": 30,           # период фоновой проверки, мин
    "bc_text": "",                # текст последней рассылки
    "bc_min_delay": 25,           # пауза между сообщениями, сек (мин)
    "bc_max_delay": 60,           # пауза между сообщениями, сек (макс)
    "bc_daily_cap": 100,          # максимум сообщений в день
    "bc_max_chats": 200,          # максимум чатов в одной рассылке
    "bc_sent": {"date": "", "count": 0},   # счётчик за сегодня
    "reminder_log": {},           # {deal_id: {"first": ts, "last": ts, "count": n}}
}
HOURS_MIN, HOURS_MAX = 1, 720
DAYS_MIN, DAYS_MAX = 1, 30
MAXR_MIN, MAXR_MAX = 1, 10
CAP_MIN, CAP_MAX = 5, 500
DELAY_MIN, DELAY_MAX = 10, 300
MAX_CHATS_LIMIT = 1000
REMIND_TEXT_MIN = 10
REMIND_TEXT_MAX = 800
BC_TEXT_MIN = 5
BC_TEXT_MAX = 1000
DEAL_PAGES = 5                 # страниц сделок за скан (по 24)
CHAT_PAGES = 10                # страниц чатов за подсчёт
SEND_PAUSE_BETWEEN_REMINDS = 4  # сек между напоминаниями разных покупателям
SCAN_JITTER = 45               # сек случайного сдвига цикла

DEAL_URL = "https://playerok.com/deal/{}/"

logger = logging.getLogger(f"plugin.{PREFIX}")

# Состояние запущенной рассылки (в рамках процесса)
_bc = {"running": False, "stop": False, "sent": 0, "failed": 0, "skipped": 0, "total": 0, "errors": []}


# ── Конфиг ───────────────────────────────────────────────────────────────────


def _config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            stored = json.load(f)
    except Exception:
        stored = {}
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in (stored or {}).items() if k in DEFAULT_CONFIG})
    # вложенные структуры по умолчанию не шарим между конфигами
    if "bc_sent" not in (stored or {}):
        cfg["bc_sent"] = dict(DEFAULT_CONFIG["bc_sent"])
    if "reminder_log" not in (stored or {}):
        cfg["reminder_log"] = {}
    return cfg


def _save_config(cfg: dict) -> None:
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Не удалось сохранить конфиг плагина: %s", e)


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _sent_today(cfg) -> int:
    sent = cfg.get("bc_sent") or {}
    return int(sent.get("count", 0) or 0) if sent.get("date") == _today() else 0


def _bump_sent_today(cfg, n: int = 1) -> None:
    sent = cfg.get("bc_sent") or {}
    if sent.get("date") != _today():
        sent = {"date": _today(), "count": 0}
    sent["count"] = int(sent.get("count", 0) or 0) + n
    cfg["bc_sent"] = sent


# ── Логика напоминаний ───────────────────────────────────────────────────────


def format_remind_text(tpl: str, buyer: str, item: str, deal_id: str) -> str:
    """Подставляет {buyer}, {item}, {deal_url}; неизвестные скобки не трогает."""
    out = str(tpl or "")
    out = out.replace("{buyer}", str(buyer or "покупатель"))
    out = out.replace("{item}", str(item or "заказ"))
    out = out.replace("{deal_url}", DEAL_URL.format(deal_id) if deal_id else "")
    return out


def parse_created_at(raw) -> "datetime | None":
    """ISO-строка Playerok → datetime (UTC); None если не распарсилось."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def should_remind(deal_id: str, cfg: dict, now_ts: float | None = None, created: "datetime | None" = None) -> bool:
    """Пора ли напоминать: возраст сделки, период, лимит попыток."""
    now_ts = now_ts if now_ts is not None else time.time()
    log = (cfg.get("reminder_log") or {}).get(deal_id) or {}
    count = int(log.get("count", 0) or 0)
    if count >= int(cfg.get("remind_max", 3) or 3):
        return False
    first = log.get("first")
    if first is None:
        first = created.timestamp() if created is not None else now_ts
    after_hours = max(int(cfg.get("remind_after_hours", 24) or 24), 1) * 3600
    if now_ts - float(first) < after_hours:
        return False
    last = float(log.get("last", 0) or 0)
    every_days = max(int(cfg.get("remind_every_days", 1) or 1), 1) * 86400
    if last and now_ts - last < every_days:
        return False
    return True


def _mark_reminded(cfg, deal_id: str, now_ts: float, first_ts: float | None = None) -> None:
    log = cfg.setdefault("reminder_log", {})
    entry = log.get(deal_id) or {}
    if entry.get("first") is None and first_ts is not None:
        entry["first"] = first_ts
    elif entry.get("first") is None:
        entry["first"] = now_ts
    entry["last"] = now_ts
    entry["count"] = int(entry.get("count", 0) or 0) + 1
    log[deal_id] = entry
    # держим журнал компактным: последние 300 сделок
    if len(log) > 300:
        for k in sorted(log.keys(), key=lambda k: float(log[k].get("last", 0) or 0))[: len(log) - 300]:
            log.pop(k, None)


def _chat_eligible(chat) -> bool:
    """Годен ли чат для рассылки: личный, активный, разрешено писать."""
    if chat is None:
        return False
    cid = str(getattr(chat, "id", "") or "")
    if not cid:
        return False
    if getattr(chat, "type", None) not in (ChatTypes.PM,):
        return False
    if getattr(chat, "status", None) == ChatStatuses.FINISHED:
        return False
    if getattr(chat, "is_texting_allowed", None) is False:
        return False
    return True


def _scan_candidates_sync(plbot, cfg) -> list[dict]:
    """Сделки «Отправлен» (продажи), по которым пора напомнить. Синхронно."""
    account = getattr(plbot, "account", None)
    if account is None:
        return []
    out: list[dict] = []
    cursor = None
    log_changed = False
    for _page in range(DEAL_PAGES):
        page = account.get_deals(
            count=24, statuses=[ItemDealStatuses.SENT],
            direction=ItemDealDirections.OUT, after_cursor=cursor,
        )
        deals = list(getattr(page, "deals", []) or [])
        for d in deals:
            buyer_obj = getattr(d, "user", None)
            buyer_id = str(getattr(buyer_obj, "id", "") or "")
            if buyer_id and buyer_id == str(getattr(account, "id", "") or ""):
                continue  # своя покупка
            deal_id = str(getattr(d, "id", "") or "")
            if not deal_id:
                continue
            item = getattr(d, "item", None)
            item_name = str(getattr(item, "name", "") or "заказ")
            buyer_name = str(getattr(buyer_obj, "username", "") or "покупатель")
            chat_id = str(getattr(getattr(d, "chat", None), "id", "") or "")
            created = parse_created_at(getattr(d, "created_at", None))
            log = (cfg.get("reminder_log") or {}).get(deal_id) or {}
            if not log:
                first_ts = created.timestamp() if created else time.time()
                cfg.setdefault("reminder_log", {})[deal_id] = {"first": first_ts, "last": 0, "count": 0}
                log_changed = True
            if not chat_id:
                continue
            if should_remind(deal_id, cfg, created=created):
                out.append({
                    "deal_id": deal_id, "chat_id": chat_id,
                    "buyer": buyer_name, "item": item_name,
                    "count": int((cfg.get("reminder_log") or {}).get(deal_id, {}).get("count", 0) or 0),
                })
        page_info = getattr(page, "page_info", None)
        cursor = getattr(page_info, "end_cursor", None) if page_info else None
        if not cursor or not getattr(page_info, "has_next_page", False) or not deals:
            break
    if log_changed:
        _save_config(cfg)
    return out


def _eligible_chats_sync(plbot, cfg) -> tuple[list[str], bool]:
    """Активные личные чаты для рассылки: (id-шники, есть_ли_ещё_за_лимитом)."""
    account = getattr(plbot, "account", None)
    if account is None:
        return [], False
    ids: list[str] = []
    cursor = None
    more = False
    cap = int(cfg.get("bc_max_chats", 200) or 200)
    for _page in range(CHAT_PAGES):
        page = account.get_chats(count=24, type=ChatTypes.PM, after_cursor=cursor)
        chats = list(getattr(page, "chats", []) or [])
        for c in chats:
            if _chat_eligible(c):
                ids.append(str(getattr(c, "id", "") or ""))
        page_info = getattr(page, "page_info", None)
        cursor = getattr(page_info, "end_cursor", None) if page_info else None
        if not cursor or not getattr(page_info, "has_next_page", False) or not chats:
            more = bool(cursor and getattr(page_info, "has_next_page", False))
            break
        if len(ids) >= cap:
            more = True
            break
    return ids[:cap], more


# ── Фоновый цикл напоминаний ─────────────────────────────────────────────────


def _get_plbot():
    try:
        from plbot.playerokbot import get_playerok_bot
        return get_playerok_bot()
    except Exception:
        return None


async def _notify_owner_async(bot_obj, title: str, sub_lines: list[str],
                              rows=None, notes: list[str] | None = None,
                              deal_buttons: list[tuple[str, str]] | None = None):
    """Rich-карточка владельцу (signed_users)."""
    rows = rows or []
    fragments = [f"<b>{title}</b>"] + [l for l in sub_lines if l]
    rich_html = rm.rich_doc(fragments, rm.table_fragment(rows) if rows else "")
    plain = fragments[0] + "\n" + "\n".join(fragments[1:])
    if rows:
        plain += "\n" + rm.plain_table(rows)
    for n in (notes or []):
        rich_html += f"<p>{n}</p>"
        plain += "\n" + n
    from settings import Settings as _sett
    users = ((_sett.get("config") or {}).get("telegram", {}).get("bot", {}) or {}).get("signed_users", [])
    kb_rows = [[InlineKeyboardButton(text=t, url=u)] for t, u in (deal_buttons or [])[:4]]
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows) if kb_rows else None
    for uid in users:
        await rm.send_rich_or_plain(bot_obj, uid, rich_html, plain, reply_markup=kb)


async def _reminders_loop():
    """Фон: скан сделок → напоминания → отчёт-таблица владельцу."""
    logger.info("Цикл напоминаний запущен")
    while True:
        try:
            await asyncio.sleep(max(int(_config().get("scan_minutes", 30) or 30), 5) * 60 + random.randint(0, SCAN_JITTER))
            cfg = _config()
            if not cfg.get("reminders"):
                continue
            plbot = _get_plbot()
            if plbot is None or not getattr(plbot, "is_connected", False):
                continue
            candidates = await asyncio.to_thread(_scan_candidates_sync, plbot, cfg)
            if not candidates:
                continue
            from tgbot.telegrambot import get_telegram_bot
            tg_bot = get_telegram_bot()
            sent_rows, notes = [], []
            account = getattr(plbot, "account", None)
            for c in candidates[:20]:  # не больше 20 за цикл — аккуратность прежде всего
                if account is None:
                    break
                text = format_remind_text(cfg.get("remind_text", ""), c["buyer"], c["item"], c["deal_id"])
                try:
                    await asyncio.to_thread(account.send_message, c["chat_id"], text)
                    _mark_reminded(cfg, c["deal_id"], time.time(),
                                   first_ts=(cfg.get("reminder_log") or {}).get(c["deal_id"], {}).get("first"))
                    sent_rows.append([
                        rm.esc(c["item"][:28]),
                        "@" + rm.esc(c["buyer"][:20]),
                        f"{c['count'] + 1}/{cfg.get('remind_max', 3)}",
                    ])
                except Exception as e:
                    notes.append(f"⚠️ Не отправилось @{rm.esc(c['buyer'][:20])}: {rm.esc(str(e)[:60])}")
                await asyncio.sleep(SEND_PAUSE_BETWEEN_REMINDS)
            _save_config(cfg)
            if sent_rows:
                from tgbot import activity_log
                activity_log.log_action("remind", f"напоминаний отправлено: {len(sent_rows)}")
            if tg_bot is not None and sent_rows:
                await _notify_owner_async(
                    tg_bot.bot, "🔔 Напоминания отправлены",
                    [f"Проверяю заказы каждые {cfg.get('scan_minutes', 30)} мин. Ждём подтверждений 👌"],
                    rows=sent_rows, notes=notes,
                    headers=["Товар", "Покупатель", "Раз"],
                )
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Ошибка цикла напоминаний: %s", e)
            await asyncio.sleep(60)


async def on_post_init(*args):
    """POST_INIT: старт фонового цикла."""
    asyncio.create_task(_reminders_loop())


# ── Безопасная рассылка ──────────────────────────────────────────────────────


async def _broadcast_run(cfg: dict, chat_ids: list[str], text: str, owner_uid: int, bot_obj):
    """Сама рассылка: паузы, лимит дня, стоп-кнопка, прогресс, отчёт-таблица."""
    global _bc
    _bc.update(running=True, stop=False, sent=0, failed=0, skipped=0, total=len(chat_ids), errors=[])
    plbot = _get_plbot()
    account = getattr(plbot, "account", None) if plbot else None
    min_d = max(int(cfg.get("bc_min_delay", 25) or 25), DELAY_MIN)
    max_d = min(max(int(cfg.get("bc_max_delay", 60) or 60), min_d), DELAY_MAX)
    cap = int(cfg.get("bc_daily_cap", 100) or 100)

    stop_kb = InlineKeyboardMarkup(inline_keyboard=[[_ib("⏹ Остановить", "remind_bc_stop", "⏹")]])
    progress = None
    try:
        progress = await bot_obj.send_message(
            owner_uid,
            f"📢 <b>Рассылка запущена</b>\n\n💬 Чатов: {len(chat_ids)}\n⏱ Пауза: {min_d}–{max_d}с\n📅 Лимит: {cap}/день",
            parse_mode="HTML", reply_markup=stop_kb,
        )
    except Exception as e:
        logger.warning("Прогресс-сообщение не создалось: %s", e)

    for i, chat_id in enumerate(chat_ids, 1):
        if _bc["stop"]:
            break
        if account is None:
            break
        if _sent_today(cfg) >= cap:
            notes = [f"📅 Дневной лимит {cap} достигнут — продолжишь завтра (лимит сбрасывается в 00:00)"]
            await _notify_owner_async(bot_obj, "⏸ Рассылка приостановлена", ["Дневной лимит исчерпан"], notes=notes)
            break
        try:
            await asyncio.to_thread(account.send_message, chat_id, text)
            _bc["sent"] += 1
            _bump_sent_today(cfg)
            _save_config(cfg)
        except Exception as e:
            _bc["failed"] += 1
            if len(_bc["errors"]) < 5:
                _bc["errors"].append(str(e)[:80])
        if progress is not None and (_bc["sent"] % 5 == 0 or i == len(chat_ids) or _bc["stop"]):
            try:
                await bot_obj.edit_message_text(
                    f"📢 <b>Рассылка идёт…</b>\n\n✅ Отправлено: {_bc['sent']}/{_bc['total']}\n"
                    f"⚠️ Ошибки: {_bc['failed']}\n⏳ Осталось: ~{max(len(chat_ids) - i, 0)}",
                    chat_id=owner_uid, message_id=progress.message_id, parse_mode="HTML", reply_markup=stop_kb,
                )
            except Exception:
                pass
        await asyncio.sleep(random.uniform(min_d, max_d))

    # Итог — Rich-таблица
    stopped = "⏹ остановлена" if _bc["stop"] else "✅ завершена"
    rows = [
        ["✅ Отправлено", str(_bc["sent"])],
        ["⚠️ Ошибки", str(_bc["failed"])],
        ["📅 За сегодня", f"{_sent_today(cfg)}/{cfg.get('bc_daily_cap', 100)}"],
    ]
    notes = [f"• {rm.esc(e)}" for e in _bc["errors"][:3]]
    await _notify_owner_async(bot_obj, f"📢 Рассылка {stopped}",
                              [f"Текст: «{rm.esc(text[:64])}…»" if len(text) > 64 else f"Текст: «{rm.esc(text)}»"],
                              rows=rows, notes=notes, headers=None)
    _bc["running"] = False


def _bc_menu_text(cfg) -> str:
    sent_today = _sent_today(cfg)
    bc_text = str(cfg.get("bc_text") or "")
    text_line = f"«{html.escape(bc_text[:80])}{'…' if len(bc_text) > 80 else ''}»" if bc_text else "❌ не задан"
    running_line = "\n🚨 <b>Рассылка сейчас идёт</b> — можно остановить кнопкой в чате." if _bc["running"] else ""
    return (
        "📢 <b>Безопасная рассылка по Playerok</b>\n\n"
        "Пишешь один текст — бот отправит его во все активные чаты "
        "с паузами и дневным лимитом, чтобы Playerok не счёл это спамом.\n\n"
        f"✍️ <b>Текст:</b> {text_line}\n"
        f"⏱ <b>Пауза:</b> {cfg.get('bc_min_delay', 25)}–{cfg.get('bc_max_delay', 60)} сек\n"
        f"📅 <b>Лимит:</b> {sent_today}/{cfg.get('bc_daily_cap', 100)} за сегодня\n"
        f"💬 <b>Максимум чатов:</b> {cfg.get('bc_max_chats', 200)}{running_line}\n\n"
        "⚡️ Паузы 25–60с — как живой человек. Огромные рассылки лучше растянуть на 2 дня."
    )


def _bc_menu_kb(cfg) -> InlineKeyboardMarkup:
    rows = [
        [_ib("✍️ Написать текст", "remind_bc_text", "✍️")],
        [
            _ib(f"⏱ {cfg.get('bc_min_delay', 25)}–{cfg.get('bc_max_delay', 60)}с", "remind_bc_delay"),
            _ib(f"📅 {cfg.get('bc_daily_cap', 100)}/день", "remind_bc_cap"),
        ],
        [_ib("🚀 Запустить рассылку", "remind_bc_start", "🚀")],
        [_ib("⬅️ Назад", "remind_main", "⬅️")],
    ]
    if _bc["running"]:
        rows.insert(0, [_ib("⏹ ОСТАНОВИТЬ РАССЫЛКУ", "remind_bc_stop", "⏹")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_main(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    try:
        await callback.message.edit_text(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        await callback.message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


async def _render_bc_menu(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    try:
        await callback.message.edit_text(_bc_menu_text(cfg), reply_markup=_bc_menu_kb(cfg), parse_mode="HTML")
    except Exception:
        await callback.message.answer(_bc_menu_text(cfg), reply_markup=_bc_menu_kb(cfg), parse_mode="HTML")


# ── Экраны ───────────────────────────────────────────────────────────────────


def _screen_text(cfg) -> str:
    sent_today = _sent_today(cfg)
    tpl = str(cfg.get("remind_text") or "")
    return (
        "🔔 <b>Напоминания и рассылка</b>\n\n"
        f"{_STATUS(cfg.get('reminders'))} <b>Напоминания о заказах</b>\n"
        f"     ждём <b>{cfg.get('remind_after_hours', 24)}ч</b> → пишем раз в "
        f"<b>{cfg.get('remind_every_days', 1)}д</b>, до <b>{cfg.get('remind_max', 3)} раз</b>\n"
        f"     проверка каждые {cfg.get('scan_minutes', 30)} мин\n"
        f"     ✍️ шаблон: «{html.escape(tpl[:56])}…»\n\n"
        f"{_STATUS(_bc['running'])} <b>Рассылка по Playerok</b>\n"
        f"     сегодня: <b>{sent_today}/{cfg.get('bc_daily_cap', 100)}</b> · "
        f"пауза {cfg.get('bc_min_delay', 25)}–{cfg.get('bc_max_delay', 60)}с\n\n"
        "💡 Напоминание получает покупатель, который не подтвердил заказ "
        "(статус «Отправлен»). Красивые отчёты-таблицы приходят сюда."
    )


def _screen_kb(cfg) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib(f"{_STATUS(cfg.get('reminders'))} Напоминания", "remind_toggle_reminders", "🔔"),
         _ib("✍️ Шаблон", "remind_edit_text", "✍️")],
        [_ib(f"⏰ {cfg.get('remind_after_hours', 24)}ч", "remind_hours"),
         _ib(f"🔁 {cfg.get('remind_every_days', 1)}д", "remind_days"),
         _ib(f"🔢 до {cfg.get('remind_max', 3)}", "remind_maxn")],
        [_ib(f"📢 Рассылка ({_sent_today(cfg)}/{cfg.get('bc_daily_cap', 100)})", "remind_bc_menu", "📢")],
        [_ib("🧪 Тест — кто получит напоминание", "remind_dryrun", "🧪")],
    ])


router = Router()

_STATUS = lambda flag: "🟢" if flag else "🔴"


class RemindStates(StatesGroup):
    waiting_for_remind_text = State()
    waiting_for_hours = State()
    waiting_for_days = State()
    waiting_for_max = State()
    waiting_for_bc_text = State()
    waiting_for_bc_delay = State()
    waiting_for_bc_cap = State()


@router.message(Command("remind"))
async def cmd_remind(message: Message, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    await message.reply(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "remind_main")
async def cb_main(callback: CallbackQuery, state: FSMContext):
    await _render_main(callback, state)
    await callback.answer()


@router.callback_query(F.data == "remind_toggle_reminders")
async def cb_toggle_reminders(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["reminders"] = not bool(cfg.get("reminders"))
    _save_config(cfg)
    await callback.answer("Напоминания: " + _STATUS(cfg["reminders"]))
    await _render_main(callback, state)


@router.callback_query(F.data == "remind_edit_text")
async def cb_edit_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_remind_text)
    await callback.message.answer(
        "✍️ Пришли шаблон напоминания.\n"
        "Подставятся: <code>{buyer}</code> — юз покупателя, <code>{item}</code> — товар, "
        "<code>{deal_url}</code> — ссылка на заказ.",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(RemindStates.waiting_for_remind_text, F.text)
async def msg_remind_text(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not REMIND_TEXT_MIN <= len(raw) <= REMIND_TEXT_MAX:
        await message.reply(f"❌ Длина — {REMIND_TEXT_MIN}–{REMIND_TEXT_MAX} символов. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["remind_text"] = raw
    _save_config(cfg)
    await state.set_state(None)
    await message.reply("✅ Шаблон сохранён")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


async def _ask_number(message_or_answer, prompt: str, state: FSMContext, target_state: State):
    await state.set_state(target_state)
    await message_or_answer(prompt, parse_mode="HTML")


@router.callback_query(F.data == "remind_hours")
async def cb_hours(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_hours)
    await callback.message.answer(f"⏰ Через сколько часов напоминать первому разу? ({HOURS_MIN}–{HOURS_MAX})")
    await callback.answer()


@router.message(RemindStates.waiting_for_hours, F.text)
async def msg_hours(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not HOURS_MIN <= int(raw) <= HOURS_MAX:
        await message.reply(f"❌ Число {HOURS_MIN}–{HOURS_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["remind_after_hours"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Первый напоминание через {raw}ч")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "remind_days")
async def cb_days(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_days)
    await callback.message.answer(f"🔁 Как часто напоминать? Раз в N дней ({DAYS_MIN}–{DAYS_MAX})")
    await callback.answer()


@router.message(RemindStates.waiting_for_days, F.text)
async def msg_days(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not DAYS_MIN <= int(raw) <= DAYS_MAX:
        await message.reply(f"❌ Число {DAYS_MIN}–{DAYS_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["remind_every_days"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Повтор раз в {raw}д")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "remind_maxn")
async def cb_maxn(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_max)
    await callback.message.answer(f"🔢 Максимум напоминаний на одну сделку ({MAXR_MIN}–{MAXR_MAX})")
    await callback.answer()


@router.message(RemindStates.waiting_for_max, F.text)
async def msg_max(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not MAXR_MIN <= int(raw) <= MAXR_MAX:
        await message.reply(f"❌ Число {MAXR_MIN}–{MAXR_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["remind_max"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Лимит: {raw} напоминаний на сделку")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


# ── Рассылка: UI ─────────────────────────────────────────────────────────────


@router.callback_query(F.data == "remind_bc_menu")
async def cb_bc_menu(callback: CallbackQuery, state: FSMContext):
    await _render_bc_menu(callback, state)
    await callback.answer()


@router.callback_query(F.data == "remind_bc_text")
async def cb_bc_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_bc_text)
    await callback.message.answer(
        f"✍️ Пришли текст рассылки ({BC_TEXT_MIN}–{BC_TEXT_MAX} символов).\n"
        "Совет: короткий живой текст работает лучше длинного 🎯",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(RemindStates.waiting_for_bc_text, F.text)
async def msg_bc_text(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not BC_TEXT_MIN <= len(raw) <= BC_TEXT_MAX:
        await message.reply(f"❌ Длина — {BC_TEXT_MIN}–{BC_TEXT_MAX} символов. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["bc_text"] = raw
    _save_config(cfg)
    await state.set_state(None)
    await message.reply("✅ Текст рассылки сохранён")
    await message.answer(_bc_menu_text(cfg), reply_markup=_bc_menu_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "remind_bc_delay")
async def cb_bc_delay(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_bc_delay)
    await callback.message.answer(
        f"⏱ Пауза между сообщениями: <code>мин-макс</code> в секундах.\n"
        f"Например: <code>25-60</code> ({DELAY_MIN}–{DELAY_MAX})",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(RemindStates.waiting_for_bc_delay, F.text)
async def msg_bc_delay(message: Message, state: FSMContext):
    raw = (message.text or "").strip().replace(" ", "")
    m = re.fullmatch(r"(\d+)[-\–](\d+)", raw)
    if not m:
        await message.reply("❌ Формат: 25-60. Пришли ещё раз.")
        return
    lo, hi = int(m.group(1)), int(m.group(2))
    if not DELAY_MIN <= lo <= hi <= DELAY_MAX:
        await message.reply(f"❌ Числа {DELAY_MIN}–{DELAY_MAX}, мин ≤ макс. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["bc_min_delay"], cfg["bc_max_delay"] = lo, hi
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Пауза {lo}–{hi}с")
    await message.answer(_bc_menu_text(cfg), reply_markup=_bc_menu_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "remind_bc_cap")
async def cb_bc_cap(callback: CallbackQuery, state: FSMContext):
    await state.set_state(RemindStates.waiting_for_bc_cap)
    await callback.message.answer(f"📅 Дневной лимит сообщений ({CAP_MIN}–{CAP_MAX})")
    await callback.answer()


@router.message(RemindStates.waiting_for_bc_cap, F.text)
async def msg_bc_cap(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not CAP_MIN <= int(raw) <= CAP_MAX:
        await message.reply(f"❌ Число {CAP_MIN}–{CAP_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["bc_daily_cap"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Лимит {raw}/день")
    await message.answer(_bc_menu_text(cfg), reply_markup=_bc_menu_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "remind_bc_start")
async def cb_bc_start(callback: CallbackQuery, state: FSMContext):
    """Подготовка: считаем чаты, показываем превью и подтверждение."""
    if _bc["running"]:
        await callback.answer("🚨 Рассылка уже идёт — останови её кнопкой", show_alert=True)
        return
    cfg = _config()
    text = str(cfg.get("bc_text") or "").strip()
    if len(text) < BC_TEXT_MIN:
        await callback.answer("Сначала задай текст рассылки ✍️", show_alert=True)
        return
    await callback.answer("⏳ Считаю чаты…")
    plbot = _get_plbot()
    if plbot is None or not getattr(plbot, "is_connected", False):
        await callback.message.answer("🔴 Нет подключения к Playerok — включи сессию и попробуй снова")
        return
    try:
        chat_ids, more = await asyncio.to_thread(_eligible_chats_sync, plbot, cfg)
    except Exception as e:
        await callback.message.answer(f"❌ Не удалось получить чаты: {html.escape(str(e)[:100])}")
        return
    if not chat_ids:
        await callback.message.answer("💬 Активных чатов не нашлось — рассылать некому")
        return
    left = max(int(cfg.get("bc_daily_cap", 100) or 100) - _sent_today(cfg), 0)
    will_send = min(len(chat_ids), left)
    note = f"\n⚠️ Чатов больше лимита — сегодня уйдёт {will_send}, остальное завтра." if more else ""
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [_ib(f"✅ Запустить на {will_send} чатов", "remind_bc_confirm", "🚀")],
        [_ib("❌ Отмена", "remind_bc_menu", "❌")],
    ])
    await callback.message.answer(
        "📣 <b>Проверь перед запуском</b>\n\n"
        f"💬 Чатов найдено: <b>{len(chat_ids)}</b>{note}\n"
        f"📅 Осталось на сегодня: <b>{left}</b> сообщений\n"
        f"⏱ Пауза: {cfg.get('bc_min_delay', 25)}–{cfg.get('bc_max_delay', 60)}с → "
        f"займёт ~{(will_send * (cfg.get('bc_min_delay', 25) + cfg.get('bc_max_delay', 60)) // 2) // 60} мин\n\n"
        f"<blockquote>{html.escape(text[:400])}</blockquote>",
        parse_mode="HTML", reply_markup=kb,
    )


@router.callback_query(F.data == "remind_bc_confirm")
async def cb_bc_confirm(callback: CallbackQuery, state: FSMContext):
    if _bc["running"]:
        await callback.answer("🚨 Уже идёт", show_alert=True)
        return
    cfg = _config()
    text = str(cfg.get("bc_text") or "").strip()
    if len(text) < BC_TEXT_MIN:
        await callback.answer("Нет текста", show_alert=True)
        return
    plbot = _get_plbot()
    if plbot is None or not getattr(plbot, "is_connected", False):
        await callback.answer("🔴 Нет подключения к Playerok", show_alert=True)
        return
    chat_ids, more = await asyncio.to_thread(_eligible_chats_sync, plbot, cfg)
    if not chat_ids:
        await callback.answer("Чатов нет", show_alert=True)
        return
    await callback.answer("🚀 Поехали!")
    from tgbot.telegrambot import get_telegram_bot
    tg_bot = get_telegram_bot()
    bot_obj = tg_bot.bot if tg_bot else callback.bot
    asyncio.create_task(_broadcast_run(cfg, chat_ids, text, callback.from_user.id, bot_obj))


@router.callback_query(F.data == "remind_bc_stop")
async def cb_bc_stop(callback: CallbackQuery, state: FSMContext):
    if _bc["running"]:
        _bc["stop"] = True
        await callback.answer("⏹ Останавливаю — доделаю текущий шаг и остановлюсь")
    else:
        await callback.answer("Сейчас ничего не рассылается")
    await _render_bc_menu(callback, state)


# ── Тестовый прогон ──────────────────────────────────────────────────────────


@router.callback_query(F.data == "remind_dryrun")
async def cb_dryrun(callback: CallbackQuery, state: FSMContext):
    """🧪 Кому уходит напоминание прямо сейчас + сколько чатов для рассылки."""
    cfg = _config()
    plbot = _get_plbot()
    rows, notes = [], []
    if plbot is None or not getattr(plbot, "is_connected", False):
        notes.append("🔴 Playerok не подключён — включи сессию")
    else:
        try:
            candidates = await asyncio.to_thread(_scan_candidates_sync, plbot, cfg)
            waiting = await asyncio.to_thread(_sent_waiting_sync, plbot, cfg)
            for c in candidates[:8]:
                rows.append([
                    rm.esc(c["item"][:26]),
                    "@" + rm.esc(c["buyer"][:18]),
                    f"{c['count']}/{cfg.get('remind_max', 3)}",
                ])
            notes.append(f"⏳ Сделок в статусе «Отправлен»: {waiting}")
            if len(candidates) > 8:
                notes.append(f"…и ещё {len(candidates) - 8}")
            if cfg.get("reminders") is False:
                notes.append("ℹ️ Напоминания выключены — это только прогноз. Включи кнопкой 🔔")
        except Exception as e:
            notes.append(f"⚠️ Ошибка скана: {rm.esc(str(e)[:80])}")
    rich_html = rm.rich_doc(
        ["<b>🧪 Тестовый прогон напоминаний</b>", f"Правила: через {cfg.get('remind_after_hours', 24)}ч, раз в {cfg.get('remind_every_days', 1)}д, до {cfg.get('remind_max', 3)} раз"],
        rm.table_fragment(rows, headers=["Товар", "Покупатель", "Раз"]) if rows else "",
    )
    plain = "🧪 <b>Тестовый прогон напоминаний</b>\nПравила: через " + str(cfg.get('remind_after_hours', 24)) + "ч"
    if rows:
        plain += "\n" + rm.plain_table(rows, headers=["Товар", "Покупатель", "Раз"])
    for n in notes:
        rich_html += f"<p>{n}</p>"
        plain += "\n" + n
    from tgbot.telegrambot import get_telegram_bot
    tg_bot = get_telegram_bot()
    bot_obj = tg_bot.bot if tg_bot else callback.bot
    await rm.send_rich_or_plain(bot_obj, callback.message.chat.id, rich_html, plain)
    await callback.answer()


def _sent_waiting_sync(plbot, cfg) -> int:
    """Сколько продаж сейчас ждёт подтверждения покупателя."""
    account = getattr(plbot, "account", None)
    if account is None:
        return 0
    total = 0
    cursor = None
    for _page in range(DEAL_PAGES):
        page = account.get_deals(
            count=24, statuses=[ItemDealStatuses.SENT],
            direction=ItemDealDirections.OUT, after_cursor=cursor,
        )
        deals = list(getattr(page, "deals", []) or [])
        total += sum(
            1 for d in deals
            if str(getattr(getattr(d, "user", None), "id", "") or "") != str(getattr(account, "id", "") or "")
        )
        page_info = getattr(page, "page_info", None)
        cursor = getattr(page_info, "end_cursor", None) if page_info else None
        if not cursor or not getattr(page_info, "has_next_page", False) or not deals:
            break
    return total


BOT_EVENT_HANDLERS = {"POST_INIT": [on_post_init]}
PLAYEROK_EVENT_HANDLERS = {}
TELEGRAM_BOT_ROUTERS = [router]
BOT_COMMANDS = [{"command": "remind", "description": "Напоминания о заказах и рассылка"}]
