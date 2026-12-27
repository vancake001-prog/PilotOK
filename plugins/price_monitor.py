# -*- coding: utf-8 -*-
"""
📉 Плагин «Мониторинг конкурентов» для PilotOK v1.0.

Следит за товарами на маркете Playerok: если кто-то продаёт такой же товар
ДЕШЕВЛЕ твоей цены больше чем на Δ₽ — присылает алерт с топ-3 конкурентами
и ссылками. Проверка раз в N минут (по умолчанию час), не чаще одного
алерта на товар за 6 часов — без спама.

Правило мониторинга = игра + часть названия товара + твоя цена.
"""
import asyncio
import html
import json
import logging
import os
import random
import time

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from tgbot import activity_log
from tgbot import rich_messages as rm
from tgbot.templates.menu import _ib

PREFIX = "monitor"
VERSION = "1.0.0"
NAME = "Мониторинг конкурентов"
DESCRIPTION = (
    "Следит за ценами маркета по твоим товарам и предупреждает, когда "
    "конкуренты продают дешевле тебя — с топ-3 и ссылками."
)
AUTHORS = "PilotOK"
LINKS = "https://t.me/back1ln"

CONFIG_PATH = os.path.join("bot_settings", "plugin_monitor.json")
DEFAULT_CONFIG = {
    "enabled": False,
    "interval_minutes": 60,   # период проверки
    "delta": 10,              # alerted, если конкурент дешевле на Δ₽ и больше
    "rules": [],              # [{game, name, my_price}]
    "alert_log": {},          # {"0": ts} — последний алерт по правилу
}
MAX_RULES = 10
RULE_LEN = 60
PRICE_MIN, PRICE_MAX = 1, 1000000
INTERVAL_MIN, INTERVAL_MAX = 15, 720
DELTA_MIN, DELTA_MAX = 1, 10000
COOLDOWN_HOURS = 6
PAGES = 2                  # страниц маркета на правило за проверку
ITEM_URL = "https://playerok.com/item/{}/"

logger = logging.getLogger(f"plugin.{PREFIX}")


def _config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            stored = json.load(f)
    except Exception:
        stored = {}
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in (stored or {}).items() if k in DEFAULT_CONFIG})
    if "alert_log" not in (stored or {}):
        cfg["alert_log"] = {}
    return cfg


def _save_config(cfg: dict) -> None:
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Не удалось сохранить конфиг: %s", e)


def _get_plbot():
    try:
        from plbot.playerokbot import get_playerok_bot
        return get_playerok_bot()
    except Exception:
        return None


def cheapest_sync(account, game_txt: str, name_sub: str, pages: int = PAGES) -> list[dict]:
    """Самые дешёвые подходящие товары маркета: [{name, price, ref}], по цене ↑."""
    game_want = str(game_txt or "").strip().lower()
    query = str(name_sub or "").strip().lower()
    if not game_want or not query:
        return []
    games = account.get_games(count=24)
    game = None
    for g in getattr(games, "games", []) or []:
        if game_want in str(getattr(g, "name", "") or "").lower():
            game = g
            break
    if game is None:
        return []
    found: list[dict] = []
    cursor = None
    for _page in range(max(int(pages), 1)):
        page = account.get_items(game_id=game.id, count=24, after_cursor=cursor)
        items = list(getattr(page, "items", []) or [])
        for item in items:
            name = str(getattr(item, "name", "") or "")
            price = float(getattr(item, "price", 0) or 0)
            if query in name.lower() and price > 0:
                found.append({"name": name, "price": price,
                              "ref": str(getattr(item, "slug", "") or getattr(item, "id", ""))})
        page_info = getattr(page, "page_info", None)
        cursor = getattr(page_info, "end_cursor", None) if page_info else None
        if not cursor or not getattr(page_info, "has_next_page", False) or not items:
            break
    found.sort(key=lambda x: x["price"])
    return found


def should_alert(rule: dict, items: list[dict], delta: float, last_alert_ts: float,
                 now_ts: float | None = None) -> bool:
    """Дешевле на Δ₽ и кулдаун прошёл."""
    now_ts = now_ts if now_ts is not None else time.time()
    if not items:
        return False
    min_price = float(items[0]["price"])
    my_price = float(rule.get("my_price") or 0)
    if my_price <= 0 or min_price > my_price - float(delta):
        return False
    if last_alert_ts and now_ts - float(last_alert_ts) < COOLDOWN_HOURS * 3600:
        return False
    return True


async def _send_alert(cfg: dict, rule: dict, items: list[dict]) -> None:
    rows = [[rm.esc(i["name"][:30]), f"{i['price']:.0f}₽"] for i in items[:3]]
    rich_html = rm.rich_doc(
        ["<b>📉 Тебя подрезали!</b>",
         f"🎮 {rm.esc(rule.get('game', ''))} · «{rm.esc(rule.get('name', ''))}»",
         f"Твоя цена: <b>{float(rule.get('my_price') or 0):.0f}₽</b> · мин на маркете: <b>{items[0]['price']:.0f}₽</b>"],
        rm.table_fragment(rows, headers=["Товар", "Цена"]),
    )
    plain = (f"📉 <b>Тебя подрезали!</b>\n🎮 {rm.esc(rule.get('game', ''))} · «{rm.esc(rule.get('name', ''))}»\n"
             f"Твоя цена: <b>{float(rule.get('my_price') or 0):.0f}₽</b> · мин на маркете: <b>{items[0]['price']:.0f}₽</b>\n"
             + rm.plain_table(rows, headers=["Товар", "Цена"]))
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    kb_rows = [[InlineKeyboardButton(text=f"{i['price']:.0f}₽ · {i['name'][:22]}", url=ITEM_URL.format(i["ref"]))]
               for i in items[:3]]
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows) if kb_rows else None
    from settings import Settings as _sett
    users = ((_sett.get("config") or {}).get("telegram", {}).get("bot", {}) or {}).get("signed_users", [])
    from tgbot.telegrambot import get_telegram_bot
    tg_bot = get_telegram_bot()
    if tg_bot is None:
        return
    for uid in users:
        try:
            await rm.send_rich_or_plain(tg_bot.bot, uid, rich_html, plain, reply_markup=kb)
        except Exception as e:
            logger.warning("Алерт не доставлен %s: %s", uid, e)
    activity_log.log_action("monitor", f"алерт: «{rule.get('name', '')}» — конкурент от {items[0]['price']:.0f}₽ (твоя {rule.get('my_price', 0):.0f}₽)")


async def _monitor_loop():
    logger.info("Цикл мониторинга запущен")
    while True:
        try:
            cfg = _config()
            interval = max(int(cfg.get("interval_minutes", 60) or 60), INTERVAL_MIN)
            await asyncio.sleep(interval * 60 + random.randint(0, 60))
            cfg = _config()
            if not cfg.get("enabled") or not (cfg.get("rules") or []):
                continue
            plbot = _get_plbot()
            if plbot is None or not getattr(plbot, "is_connected", False):
                continue
            account = getattr(plbot, "account", None)
            if account is None:
                continue
            for idx, rule in enumerate(cfg.get("rules") or []):
                try:
                    items = await asyncio.to_thread(
                        cheapest_sync, account, rule.get("game", ""), rule.get("name", "")
                    )
                    last = float((cfg.get("alert_log") or {}).get(str(idx), 0) or 0)
                    if should_alert(rule, items, cfg.get("delta", 10), last):
                        await _send_alert(cfg, rule, items)
                        cfg.setdefault("alert_log", {})[str(idx)] = time.time()
                        _save_config(cfg)
                except Exception as e:
                    logger.warning("Проверка правила %s не удалась: %s", idx, e)
                await asyncio.sleep(8)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Ошибка цикла мониторинга: %s", e)
            await asyncio.sleep(120)


async def on_post_init(*args):
    asyncio.create_task(_monitor_loop())


router = Router()

_STATUS = lambda flag: "🟢" if flag else "🔴"


def _screen_text(cfg) -> str:
    rules = cfg.get("rules") or []
    if rules:
        items = "\n".join(
            f"  📉 «{html.escape(str(r.get('name') or '')[:26])}» в «{html.escape(str(r.get('game') or '')[:18])}» — твоя {r.get('my_price', 0):.0f}₽"
            for r in rules
        )
    else:
        items = "  ❌ правил нет"
    return (
        "📉 <b>Мониторинг конкурентов</b>\n\n"
        f"{_STATUS(cfg.get('enabled'))} статус · проверка каждые <b>{cfg.get('interval_minutes', 60)} мин</b>\n"
        f"алерт, если конкурент дешевле на <b>{cfg.get('delta', 10)}₽</b> и больше\n\n"
        f"<b>Правила:</b>\n{items}\n\n"
        "💡 Алерты приходят не чаще раза в 6 часов на товар."
    )


def _screen_kb(cfg) -> InlineKeyboardMarkup:
    rows = [[_ib(f"{_STATUS(cfg.get('enabled'))} {'Включено' if cfg.get('enabled') else 'Выключено'}", "monitor_toggle", "📉")]]
    for i, r in enumerate(cfg.get("rules") or []):
        rows.append([_ib(f"🗑 {str(r.get('name') or '')[:24]} · {r.get('my_price', 0):.0f}₽", f"monitor_del_{i}")])
    rows.append([_ib("➕ Добавить правило", "monitor_add", "➕")])
    rows.append([_ib(f"⏱ Интервал: {cfg.get('interval_minutes', 60)} мин", "monitor_interval"),
                 _ib(f"📏 Δ {cfg.get('delta', 10)}₽", "monitor_delta")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


class MonitorStates(StatesGroup):
    waiting_for_game = State()
    waiting_for_name = State()
    waiting_for_price = State()
    waiting_for_interval = State()
    waiting_for_delta = State()


@router.message(Command("monitor"))
async def cmd_monitor(message: Message, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    await message.reply(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "monitor_toggle")
async def cb_toggle(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["enabled"] = not bool(cfg.get("enabled"))
    _save_config(cfg)
    await callback.answer("Мониторинг: " + _STATUS(cfg["enabled"]))
    try:
        await callback.message.edit_text(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        pass


@router.callback_query(F.data.startswith("monitor_del_"))
async def cb_del(callback: CallbackQuery, state: FSMContext):
    try:
        idx = int(callback.data.rsplit("_", 1)[1])
    except (ValueError, IndexError):
        idx = -1
    cfg = _config()
    rules = cfg.get("rules") or []
    if 0 <= idx < len(rules):
        removed = rules.pop(idx)
        _save_config(cfg)
        await callback.answer(f"🗑 Удалено: {str(removed.get('name') or '')[:30]}")
    try:
        await callback.message.edit_text(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        pass


@router.callback_query(F.data == "monitor_add")
async def cb_add(callback: CallbackQuery, state: FSMContext):
    await state.set_state(MonitorStates.waiting_for_game)
    await callback.message.answer("🎮 Пришли игру/раздел маркета (например: <code>Telegram Premium</code>).", parse_mode="HTML")
    await callback.answer()


@router.message(MonitorStates.waiting_for_game, F.text)
async def msg_game(message: Message, state: FSMContext):
    raw = (message.text or "").strip()[:RULE_LEN]
    await state.update_data(game=raw)
    await state.set_state(MonitorStates.waiting_for_name)
    await message.reply("🔍 Пришли часть названия товара (например: <code>Premium 1 мес</code>).", parse_mode="HTML")


@router.message(MonitorStates.waiting_for_name, F.text)
async def msg_name(message: Message, state: FSMContext):
    raw = (message.text or "").strip()[:RULE_LEN]
    await state.update_data(name=raw)
    await state.set_state(MonitorStates.waiting_for_price)
    await message.reply("💰 Пришли ТВОЮ цену за этот товар в ₽ (число).", parse_mode="HTML")


@router.message(MonitorStates.waiting_for_price, F.text)
async def msg_price(message: Message, state: FSMContext):
    raw = (message.text or "").strip().replace(" ", "").replace(",", ".")
    try:
        price = float(raw)
    except ValueError:
        await message.reply("❌ Нужно число. Пришли ещё раз.")
        return
    if not PRICE_MIN <= price <= PRICE_MAX:
        await message.reply(f"❌ Цена {PRICE_MIN}–{PRICE_MAX}₽. Пришли ещё раз.")
        return
    data = await state.get_data()
    cfg = _config()
    rules = cfg.setdefault("rules", [])
    if len(rules) >= MAX_RULES:
        await state.set_state(None)
        await message.reply(f"❌ Максимум {MAX_RULES} правил.")
        return
    rules.append({"game": data.get("game", ""), "name": data.get("name", ""), "my_price": price})
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Правило добавлено: «{html.escape(data.get('name', ''))}» — {price:.0f}₽")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "monitor_interval")
async def cb_interval(callback: CallbackQuery, state: FSMContext):
    await state.set_state(MonitorStates.waiting_for_interval)
    await callback.message.answer(f"⏱ Как часто проверять цены? Минут {INTERVAL_MIN}–{INTERVAL_MAX}.")
    await callback.answer()


@router.message(MonitorStates.waiting_for_interval, F.text)
async def msg_interval(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not INTERVAL_MIN <= int(raw) <= INTERVAL_MAX:
        await message.reply(f"❌ Число {INTERVAL_MIN}–{INTERVAL_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["interval_minutes"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Проверка каждые {raw} мин")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "monitor_delta")
async def cb_delta(callback: CallbackQuery, state: FSMContext):
    await state.set_state(MonitorStates.waiting_for_delta)
    await callback.message.answer(f"📏 Алерт, если конкурент дешевле на Δ₽ ({DELTA_MIN}–{DELTA_MAX}).")
    await callback.answer()


@router.message(MonitorStates.waiting_for_delta, F.text)
async def msg_delta(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not DELTA_MIN <= int(raw) <= DELTA_MAX:
        await message.reply(f"❌ Число {DELTA_MIN}–{DELTA_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["delta"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Алерт при разнице {raw}₽")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


BOT_EVENT_HANDLERS = {"POST_INIT": [on_post_init]}
PLAYEROK_EVENT_HANDLERS = {}
TELEGRAM_BOT_ROUTERS = [router]
BOT_COMMANDS = [{"command": "monitor", "description": "Мониторинг цен конкурентов"}]
