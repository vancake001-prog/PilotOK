# -*- coding: utf-8 -*-
"""
🩺 Плагин «Здоровье сессии» для PilotOK v1.0.

Следит за состоянием бота и предупреждает ЗАРАНЕЕ, а не постфактум:

  • 🔑 возраст cookies Playerok: если токен не обновлялся ≥ N дней —
    алерт «освежи заранее, вот-вот отвалится»;
  • 💓 часовой проб Playerok: отвечает ли, за сколько мс;
  • 🔌 флапы подключения за сутки (сколько раз отваливалась сессия).

Команда /status — панель состояния: аптайм, подключение, проб, cookies,
Telegram-сессия, что включено.
"""
import asyncio
import hashlib
import html
import json
import logging
import os
import time
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from tgbot import activity_log
from tgbot import rich_messages as rm
from tgbot import tg_user
from tgbot.templates.menu import _ib

PREFIX = "health"
VERSION = "1.0.0"
NAME = "Здоровье сессии"
DESCRIPTION = (
    "Возраст cookies с предупреждением заранее, часовые пробы Playerok, "
    "флапы подключения, панель /status."
)
AUTHORS = "PilotOK"
LINKS = "https://t.me/back1ln"

CONFIG_PATH = os.path.join("bot_settings", "plugin_health.json")
DEFAULT_CONFIG = {
    "warn_days": 3,          # предупреждать, если cookies старше N дней
    "probes": True,          # часовой проб Playerok
    # ── служебное состояние ──
    "token_first": {},       # {"hash": "...", "seen": ts}
    "flaps": {},             # {"YYYY-MM-DD": n}
    "last_probe": {},        # {"ts": ..., "ms": ..., "ok": bool}
    "started_at": 0,         # ts запуска бота
    "cookie_alert_day": "",  # когда последний раз предупреждали про cookies
    "probe_fail_streak": 0,
}
WARN_DAYS_MIN, WARN_DAYS_MAX = 1, 14

logger = logging.getLogger(f"plugin.{PREFIX}")

_state = {"prev_connected": None}


def _config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            stored = json.load(f)
    except Exception:
        stored = {}
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in (stored or {}).items() if k in DEFAULT_CONFIG})
    for key in ("token_first", "flaps", "last_probe"):
        if key not in (stored or {}):
            cfg[key] = {}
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


def token_hash(token: str) -> str:
    return hashlib.sha1(str(token or "").encode("utf-8", "ignore")).hexdigest()[:8]


def cookie_age_days(cfg: dict, token: str, now_ts: float | None = None) -> float | None:
    """Возраст текущего токена в днях (по первому sightings его хэша)."""
    now_ts = now_ts if now_ts is not None else time.time()
    th = token_hash(token)
    if not th or th == hashlib.sha1(b"").hexdigest()[:8]:
        return None
    first = cfg.get("token_first") or {}
    if first.get("hash") != th:
        return 0.0  # новый токен, возраст копится с нуля
    seen = float(first.get("seen", 0) or 0)
    if not seen:
        return 0.0
    return max((now_ts - seen) / 86400, 0.0)


def register_token(cfg: dict, token: str, now_ts: float | None = None) -> bool:
    """Фиксирует токен. Возвращает True, если токен НОВЫЙ (сброс возраста)."""
    now_ts = now_ts if now_ts is not None else time.time()
    th = token_hash(token)
    if not th:
        return False
    first = cfg.get("token_first") or {}
    if first.get("hash") != th:
        cfg["token_first"] = {"hash": th, "seen": now_ts}
        return True
    return False


def bump_flap(cfg: dict, now_ts: float | None = None) -> int:
    """+1 флап на сегодня. Возвращает счётчик за день."""
    now_ts = now_ts if now_ts is not None else time.time()
    day = datetime.fromtimestamp(now_ts).strftime("%Y-%m-%d")
    flaps = cfg.setdefault("flaps", {})
    flaps[day] = int(flaps.get(day, 0) or 0) + 1
    if len(flaps) > 14:
        for k in sorted(flaps.keys())[: len(flaps) - 14]:
            flaps.pop(k, None)
    return flaps[day]


async def _send_owner(rich_html: str, plain: str) -> None:
    from settings import Settings as _sett
    users = ((_sett.get("config") or {}).get("telegram", {}).get("bot", {}) or {}).get("signed_users", [])
    from tgbot.telegrambot import get_telegram_bot
    tg_bot = get_telegram_bot()
    if tg_bot is None:
        return
    for uid in users:
        try:
            await rm.send_rich_or_plain(tg_bot.bot, uid, rich_html, plain)
        except Exception as e:
            logger.warning("Алерт здоровья не доставлен %s: %s", uid, e)


async def _hourly_check(cfg: dict) -> None:
    """Проб Playerok + возраст cookies + алерты."""
    plbot = _get_plbot()
    account = getattr(plbot, "account", None) if plbot else None

    # 1. Проб
    if cfg.get("probes") and account is not None:
        t0 = time.perf_counter()
        ok = True
        try:
            await asyncio.to_thread(account.get_chats, 1)
        except Exception as e:
            ok = False
            logger.debug("Проб не прошёл: %s", e)
        ms = int((time.perf_counter() - t0) * 1000)
        cfg["last_probe"] = {"ts": time.time(), "ms": ms, "ok": ok}
        cfg["probe_fail_streak"] = 0 if ok else int(cfg.get("probe_fail_streak", 0) or 0) + 1
        if cfg["probe_fail_streak"] >= 3:
            activity_log.log_action("health", f"проб не проходит ×{cfg['probe_fail_streak']} — обнови cookies")
            cfg["probe_fail_streak"] = 0
            await _send_owner(
                rm.rich_doc(["<b>⚠️ Сессия Playerok отвечает с ошибками</b>",
                             "Три пробы подряд не прошли. Скоро может отвалиться совсем."], ""),
                "<b>⚠️ Сессия Playerok отвечает с ошибками</b>\nТри пробы подряд не прошли. Обнови cookies: Настройки → Авторизация.",
            )

    # 2. Возраст cookies
    from settings import Settings as _sett
    token = (((_sett.get("config") or {}).get("playerok") or {}).get("api") or {}).get("token") or ""
    if token:
        if register_token(cfg, token):
            cfg["cookie_alert_day"] = ""
            activity_log.log_action("health", "cookies обновлены — возраст сброшен")
        age = cookie_age_days(cfg, token)
        warn_days = max(int(cfg.get("warn_days", 3) or 3), 1)
        today = datetime.now().strftime("%Y-%m-%d")
        if age is not None and age >= warn_days and cfg.get("cookie_alert_day") != today:
            cfg["cookie_alert_day"] = today
            await _send_owner(
                rm.rich_doc(["<b>🔑 Cookies устаревают</b>",
                             f"Токен Playerok не обновлялся ~<b>{age:.0f} дн</b> (порог {warn_days}).",
                             "Обнови заранее: Настройки → Авторизация — чтобы бот не отвалился внезапно."], ""),
                f"<b>🔑 Cookies устаревают</b>\nТокен не обновлялся ~{age:.0f} дн. Обнови: Настройки → Авторизация.",
            )
            activity_log.log_action("health", f"cookies старше {age:.0f} дн — предупреждение отправлено")
    _save_config(cfg)


async def _health_loop():
    logger.info("Цикл здоровья запущен")
    cfg = _config()
    if not cfg.get("started_at"):
        cfg["started_at"] = time.time()
        _save_config(cfg)
    last_hourly = 0.0
    while True:
        try:
            await asyncio.sleep(60)
            cfg = _config()
            plbot = _get_plbot()
            conn = bool(plbot and getattr(plbot, "is_connected", False))
            prev = _state.get("prev_connected")
            if prev is True and conn is False:
                day_flaps = bump_flap(cfg)
                _save_config(cfg)
                activity_log.log_action("health", f"сессия отвалилась (флапов за сутки: {day_flaps})")
            _state["prev_connected"] = conn
            now = time.time()
            if now - last_hourly >= 3600:
                last_hourly = now
                await _hourly_check(cfg)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Ошибка цикла здоровья: %s", e)
            await asyncio.sleep(120)


async def on_post_init(*args):
    asyncio.create_task(_health_loop())


router = Router()


def _screen_text(cfg) -> str:
    token = ((((__import__("settings").Settings.get("config") or {}).get("playerok") or {}).get("api") or {}).get("token") or "")
    age = cookie_age_days(cfg, token)
    age_line = f"~{age:.0f} дн" if age else "—"
    return (
        "🩺 <b>Здоровье сессии</b>\n\n"
        f"🔑 Cookies живут: <b>{age_line}</b> · алерт от {cfg.get('warn_days', 3)} дн\n"
        f"{('🟢' if cfg.get('probes') else '🔴')} Часовой проб Playerok\n"
        "Алерт, если cookies стареют или сессия отвечает с ошибками.\n"
        "Панель состояния: /status"
    )


def _screen_kb(cfg) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib(f"🔑 Алерт от {cfg.get('warn_days', 3)} дн", "health_warn")],
        [_ib(("🟢 Пробы вкл" if cfg.get("probes") else "🔴 Пробы выкл"), "health_toggle_probes")],
    ])


class HealthStates(StatesGroup):
    waiting_for_warn = State()


@router.message(Command("status"))
async def cmd_status(message: Message, state: FSMContext):
    """🩺 Панель состояния бота."""
    await state.set_state(None)
    cfg = _config()
    now = time.time()
    started = float(cfg.get("started_at") or 0)
    uptime_h = (now - started) / 3600 if started else 0
    uptime_line = f"{uptime_h:.1f} ч" if uptime_h < 48 else f"{uptime_h / 24:.1f} дн"

    plbot = _get_plbot()
    conn = bool(plbot and getattr(plbot, "is_connected", False))
    today = datetime.now().strftime("%Y-%m-%d")
    flaps = int((cfg.get("flaps") or {}).get(today, 0) or 0)

    probe = cfg.get("last_probe") or {}
    if probe:
        when = datetime.fromtimestamp(float(probe.get("ts", 0) or 0))
        probe_line = f"{'✅' if probe.get('ok') else '⚠️'} {probe.get('ms', '—')} мс ({when:%H:%M})"
    else:
        probe_line = "— ещё не было"

    token = ((((__import__("settings").Settings.get("config") or {}).get("playerok") or {}).get("api") or {}).get("token") or "")
    age = cookie_age_days(cfg, token)
    age_line = f"~{age:.0f} дн" if age is not None else "—"

    try:
        st = await asyncio.to_thread(tg_user.status)
        tg_line = f"✅ @{st.get('username') or '—'} · {st.get('stars', 0)}★" if st.get("ok") else "❌ не подключена"
    except Exception:
        tg_line = "❓ не удалось проверить"

    remind_on = bool((_read_json("plugin_remind.json") or {}).get("reminders"))
    monitor_on = bool((_read_json("plugin_monitor.json") or {}).get("enabled"))

    rows = [
        ["⏱ Аптайм", uptime_line],
        ["🟢 Playerok", "✅ подключён" if conn else "🔴 отвалился"],
        ["🔌 Флапы за сутки", str(flaps)],
        ["💓 Последний проб", probe_line],
        ["🔑 Возраст cookies", age_line],
        ["🔐 TG-сессия", tg_line],
        ["🔔 Напоминания", "🟢 вкл" if remind_on else "🔴 выкл"],
        ["📉 Мониторинг", "🟢 вкл" if monitor_on else "🔴 выкл"],
    ]
    rich_html = rm.rich_doc(["<b>🩺 Состояние PilotOK</b>"], rm.table_fragment(rows))
    plain = "<b>🩺 Состояние PilotOK</b>\n" + rm.plain_table(rows)
    await rm.send_rich_or_plain(message.bot, message.chat.id, rich_html, plain)


def _read_json(name: str) -> dict:
    try:
        with open(os.path.join("bot_settings", name), encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


@router.message(Command("health"))
async def cmd_health(message: Message, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    await message.reply(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "health_warn")
async def cb_warn(callback: CallbackQuery, state: FSMContext):
    await state.set_state(HealthStates.waiting_for_warn)
    await callback.message.answer(f"🔑 Предупреждать, если cookies старше N дней ({WARN_DAYS_MIN}–{WARN_DAYS_MAX}).")
    await callback.answer()


@router.message(HealthStates.waiting_for_warn, F.text)
async def msg_warn(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit() or not WARN_DAYS_MIN <= int(raw) <= WARN_DAYS_MAX:
        await message.reply(f"❌ Число {WARN_DAYS_MIN}–{WARN_DAYS_MAX}. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["warn_days"] = int(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Буду предупреждать от {raw} дн")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "health_toggle_probes")
async def cb_probes(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["probes"] = not bool(cfg.get("probes"))
    _save_config(cfg)
    await callback.answer("Пробы: " + ("🟢" if cfg["probes"] else "🔴"))
    try:
        await callback.message.edit_text(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        pass


BOT_EVENT_HANDLERS = {"POST_INIT": [on_post_init]}
PLAYEROK_EVENT_HANDLERS = {}
TELEGRAM_BOT_ROUTERS = [router]
BOT_COMMANDS = [
    {"command": "status", "description": "Панель состояния бота"},
    {"command": "health", "description": "Настройки здоровья сессии"},
]
