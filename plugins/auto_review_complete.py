# -*- coding: utf-8 -*-
"""
🎮 Плагин «Авто-доставка заказов» для PilotOK v3.1.

Полный цикл продажи в один клик:
  1. /autoreview → задаёшь товары, за которыми следить, и действия.
  2. Покупают товар → покупатель оставляет в комментарии заказа свой @юзернейм.
  3. Плагин берёт твой Playerok-аккаунт и твою Telegram-сессию (/tglogin):
     • 💬 шлёт покупателю твой шаблон сообщения в чат сделки;
     • 🎁 находит @юзернейм в комментарии/чате заказа, разрешает его
       через Telegram и отправляет ВЫБРАННЫЙ ПОДАРОК с твоего аккаунта
       (Telegram Star Gift — списываются твои звёзды);
     • 🧾 кидает в чат заказа чек-картинку (доказательство перевода);
     • ✔️ подтверждает сделку на Playerok;
     • ⭐ отправляет отзыв.

Требования для доставки: подключённая Telegram-сессия (/tglogin) и звёзды
на твоём аккаунте. Всё остальное работает без неё.
"""
import asyncio
import html
import json
import logging
import os
import re
import time
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from playerokapi.enums import ItemDealStatuses
from playerokapi.listener.events import EventTypes

from tgbot.templates.menu import _ib
from tgbot import activity_log
from tgbot import rich_messages as rm
from tgbot import tg_user
from tgbot.tg_user import TgUserError

# ── Мета плагина ─────────────────────────────────────────────────────────────
PREFIX = "autoreview"
VERSION = "3.1.0"
NAME = "Авто-доставка заказов"
DESCRIPTION = (
    "Купили товар → сообщение, авто-дарение подарка по @юзу из комментария "
    "(с твоего аккаунта), чек в чат заказа, подтверждение и отзыв. Правила "
    "«товар → свой подарок», чёрный список, повтор доставки одной кнопкой."
)
AUTHORS = "PilotOK"
LINKS = "https://t.me/back1ln"

CONFIG_PATH = os.path.join("bot_settings", "plugin_autoreview.json")
DEFAULT_CONFIG = {
    "watch": [],                    # до 10 подстрок-названий товаров
    "message_to_buyer": False,      # 💬 сообщение покупателю
    "buyer_text": "Спасибо за покупку! Если есть вопросы — пиши сюда 👌",
    "complete": True,               # ✔️ подтверждение сделки
    "review": False,                # ⭐ отзыв (экспериментально)
    "review_text": "Спасибо за покупку! Приятно иметь дело, обращайтесь снова ❤️",
    "gift": False,                  # 🎮 авто-доставка подарка
    "gift_tg_id": 0,                # id Star Gift из каталога Telegram
    "gift_emoji": "🎁",             # эмодзи-иконка подарка
    "gift_star_count": 0,           # цена подарка в звёздах
    "gift_text": "",                # текст вместе с подарком (до 128)
    "proof": True,                  # 🧾 чек-картинка в чат заказа
    "gift_rules": [],               # правила «товар → подарок»: [{match, gift_tg_id, gift_emoji, gift_star_count, gift_text}]
    "blacklist": [],                # 🚫 юзы, которым не дарим
    "stats_daily": {},              # {"YYYY-MM-DD": {"delivered": n, "failed": n}} — для сводки дня
}
MAX_ITEMS = 10
MAX_ITEM_LEN = 80
MIN_TEXT_LEN = 5
MAX_TEXT_LEN = 500
MAX_GIFT_TEXT_LEN = 128
MAX_RULES = 10
MAX_RULE_MATCH_LEN = 60
MAX_BLACKLIST = 50
MAX_BLACKLIST_LEN = 32
RETRY_CB_PREFIX = "autoreview_retry_"
RETRY_MAX_DEAL_ID = 45
GIFT_PAGE = 8                    # подарков на страницу каталога
DONE_DEALS_LIMIT = 200
HANDLE_RETRIES = 3               # попыток найти @юз (покупатель мог ещё не написать)
HANDLE_RETRY_DELAY = 12          # секунд между попытками

DEAL_URL = "https://playerok.com/deal/{}/"

_MENTION_RE = re.compile(r"@([a-zA-Z][a-zA-Z0-9_]{3,31})")
_ID_RE = re.compile(r"\bid\b[\s:№#-]*([0-9]{4,12})\b", re.IGNORECASE)
_BARE_ID_RE = re.compile(r"(?<![\w@])([0-9]{8,10})(?![\w@])")
_JUNK_HANDLES = {"playerok", "playerok_com", "admin", "support", "durov", "telegram", "botfather"}

logger = logging.getLogger(f"plugin.{PREFIX}")


# ── Конфиг ───────────────────────────────────────────────────────────────────


def _config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            stored = json.load(f)
    except Exception:
        stored = {}
    cfg = dict(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in (stored or {}).items() if k in DEFAULT_CONFIG or k == "done_deals"})
    return cfg


def _save_config(cfg: dict) -> None:
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error("Не удалось сохранить конфиг плагина: %s", e)


def matches(item_name: str, watch_list) -> bool:
    """True — название товара содержит любую из подстрок (без учёта регистра)."""
    name = str(item_name or "").strip().lower()
    if not name:
        return False
    return any(str(w).strip().lower() in name for w in (watch_list or []) if str(w).strip())


class AutoreviewStates(StatesGroup):
    waiting_for_item = State()
    waiting_for_text = State()
    waiting_for_review_text = State()
    waiting_for_gift_text = State()
    waiting_for_rule_match = State()
    waiting_for_rule_gift = State()
    waiting_for_black_add = State()
    waiting_for_api_id = State()
    waiting_for_api_hash = State()
    waiting_for_phone = State()
    waiting_for_code = State()
    waiting_for_password = State()


# ── Telegram-уведомления владельцу ───────────────────────────────────────────


def _notify_owner(title: str, sub_lines: list[str], rows=None, notes=None,
                  deal_id: str | None = None, callback_buttons=None):
    """Rich-карточка владельцу: абзацы + таблица результатов + кнопка сделки."""
    from tgbot.telegrambot import get_telegram_bot, get_telegram_bot_loop

    tg_bot = get_telegram_bot()
    loop = get_telegram_bot_loop()
    if not tg_bot or not loop:
        logger.warning("Telegram-бот недоступен — уведомление не отправлено")
        return
    from settings import Settings as _sett
    users = ((_sett.get("config") or {}).get("telegram", {}).get("bot", {}) or {}).get("signed_users", [])

    rows = rows or []
    notes = notes or []
    rich_html = rm.rich_doc(
        [f"<b>{title}</b>"] + [l for l in sub_lines if l],
        rm.table_fragment(rows) if rows else "",
    )
    plain = f"<b>{title}</b>\n" + "\n".join(l for l in sub_lines if l)
    if rows:
        plain += "\n" + rm.plain_table(rows)
    for n in notes:
        rich_html += f"<p>{n}</p>"
        plain += "\n" + n
    kb_rows = [[InlineKeyboardButton(text="🔗 Открыть сделку", url=DEAL_URL.format(deal_id))]] if deal_id else []
    for t, cb in (callback_buttons or [])[:2]:
        kb_rows.append([InlineKeyboardButton(text=str(t), callback_data=str(cb)[:64])])
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows) if kb_rows else None

    async def _send():
        for uid in users:
            try:
                await rm.send_rich_or_plain(tg_bot.bot, uid, rich_html, plain, reply_markup=kb)
            except Exception as e:
                logger.warning("Уведомление не доставлено %s: %s", uid, e)

    asyncio.run_coroutine_threadsafe(_send(), loop)


# ── Поиск @юзернейма покупателя ──────────────────────────────────────────────


def extract_handle(text: str) -> tuple[str, str] | None:
    """('mention'|'id'|'bare_id', значение) из текста комментария/сообщения."""
    raw = str(text or "")
    if not raw:
        return None
    for m in _MENTION_RE.finditer(raw):
        handle = m.group(1).lower()
        if handle not in _JUNK_HANDLES:
            return ("mention", handle)
    m = _ID_RE.search(raw)
    if m:
        return ("id", m.group(1))
    m = _BARE_ID_RE.search(raw)
    if m:
        return ("bare_id", m.group(1))
    return None


def _collect_texts_sync(plbot, deal_id: str, chat_id: str) -> list[str]:
    """Комментарий покупателя + его сообщения в чате заказа (свежие — первыми)."""
    texts: list[str] = []
    account = getattr(plbot, "account", None)
    if account is None:
        return texts
    try:
        fresh = account.get_deal(deal_id)
        comment = str(getattr(fresh, "comment_from_buyer", "") or "").strip()
        if comment:
            texts.append(comment)
    except Exception as e:
        logger.debug("Не удалось получить сделку %s: %s", deal_id, e)
    if chat_id:
        try:
            my_id = str(getattr(account, "id", "") or "")
            msgs = account.get_chat_messages(chat_id, count=20)
            for m in (getattr(msgs, "messages", []) or [])[:10]:
                author_id = str(getattr(getattr(m, "user", None), "id", "") or "")
                if author_id and author_id == my_id:
                    continue  # свои сообщения не смотрим
                t = str(getattr(m, "text", "") or "").strip()
                if t:
                    texts.append(t)
        except Exception as e:
            logger.debug("Не удалось прочитать чат %s: %s", chat_id, e)
    return texts


def _find_handle_with_retry(plbot, deal_id: str, chat_id: str) -> tuple[str, str] | None:
    """До HANDLE_RETRIES попыток — покупатель мог оставить юз с задержкой."""
    for attempt in range(HANDLE_RETRIES):
        for text in _collect_texts_sync(plbot, deal_id, chat_id):
            found = extract_handle(text)
            if found:
                return found
        if attempt < HANDLE_RETRIES - 1:
            time.sleep(HANDLE_RETRY_DELAY)
    return None


# ── Доставка подарка ─────────────────────────────────────────────────────────


def _delivery_sync(plbot, cfg: dict, deal_id: str, chat_id: str, item_name: str = "", buyer: str = ""):
    """Полный цикл доставки. Возвращает (ok, err, meta)."""
    if _is_blacklisted(cfg, buyer):
        return (False, "покупатель в чёрном списке — подарок не отправлен, подтверди сделку вручную", {"blacklisted": True})
    found = _find_handle_with_retry(plbot, deal_id, chat_id)
    meta: dict = {}
    if not found:
        return (False, "покупатель не оставил @юзернейм в комментарии заказа — глянь чат сделки и отправь подарок вручную", meta)
    kind, value = found
    meta.update({"handle": value, "kind": kind})
    if _is_blacklisted(cfg, value):
        return (False, "покупатель в чёрном списке — подарок не отправлен, подтверди сделку вручную", {"blacklisted": True})

    if not tg_user.has_credentials():
        return (False, "Telegram-сессия не подключена — нажми /tglogin и войди (2 минуты)", meta)

    gift = _gift_for_item(cfg, item_name)
    gid = int((gift or {}).get("gift_tg_id") or 0)
    if not gid:
        return (False, "не выбран подарок — /autoreview → 🎮 Доставка → 🎁 Выбрать", meta)
    meta["gift"] = gift

    # резолв юза
    try:
        if kind == "mention":
            who = tg_user.resolve_username(value)
        else:
            who = tg_user.resolve_id(int(value))
    except TgUserError as e:
        return (False, str(e), meta)
    meta["resolved_username"] = str(who.get("username") or "")
    meta["resolved_id"] = int(who.get("id") or 0)

    # отправка подарка
    try:
        res = tg_user.send_gift(user_id=who["id"], gift_id=gid,
                                gift_text=str((gift or {}).get("gift_text") or ""))
    except TgUserError as e:
        return (False, str(e), meta)
    meta["result"] = res
    activity_log.log_action("autoreview", f"подарок доставлен {meta.get('handle', '')} ({_gift_desc_params(gift, cfg)})")
    return (True, "", meta)


def _gift_for_item(cfg: dict, item_name: str) -> dict | None:
    """Подарок для товара: первое подходящее правило, иначе глобальный.

    Возвращает {"gift_tg_id", "gift_emoji", "gift_star_count", "gift_text", "rule"} | None.
    """
    name = str(item_name or "").strip().lower()
    for rule in (cfg.get("gift_rules") or []):
        match = str(rule.get("match") or "").strip().lower()
        if match and match in name and int(rule.get("gift_tg_id") or 0):
            return {
                "gift_tg_id": int(rule.get("gift_tg_id") or 0),
                "gift_emoji": str(rule.get("gift_emoji") or "🎁"),
                "gift_star_count": int(rule.get("gift_star_count") or 0),
                "gift_text": str(rule.get("gift_text") or ""),
                "rule": match,
            }
    if int(cfg.get("gift_tg_id") or 0):
        return {
            "gift_tg_id": int(cfg.get("gift_tg_id") or 0),
            "gift_emoji": str(cfg.get("gift_emoji") or "🎁"),
            "gift_star_count": int(cfg.get("gift_star_count") or 0),
            "gift_text": str(cfg.get("gift_text") or ""),
            "rule": "",
        }
    return None


def _gift_desc_params(gift: dict | None, cfg: dict) -> str:
    if not gift:
        return "🎁 · 0★"
    return f"{gift.get('gift_emoji') or '🎁'} · {gift.get('gift_star_count') or 0}★"


def _is_blacklisted(cfg: dict, *candidates: str) -> bool:
    bl = {str(b).strip().lower().lstrip("@") for b in (cfg.get("blacklist") or []) if str(b).strip()}
    if not bl:
        return False
    for c in candidates:
        cc = str(c or "").strip().lower().lstrip("@")
        if cc and cc in bl:
            return True
    return False


def _bump_daily(cfg: dict, key: str) -> None:
    day = datetime.now().strftime("%Y-%m-%d")
    stats = cfg.setdefault("stats_daily", {})
    day_stats = stats.setdefault(day, {"delivered": 0, "failed": 0})
    day_stats[key] = int(day_stats.get(key, 0) or 0) + 1
    # держим последние 14 дней
    if len(stats) > 14:
        for k in sorted(stats.keys())[: len(stats) - 14]:
            stats.pop(k, None)


def _gift_desc(cfg: dict) -> str:
    return f"{cfg.get('gift_emoji') or '🎁'} · {cfg.get('gift_star_count') or 0}★"


def _receipt_png(handle_display: str, resolved: str, gift_desc: str, deal_id: str, seller: str = "") -> bytes:
    """Чек-картинка «доказательство перевода» для чата заказа."""
    from PIL import Image, ImageDraw, ImageFont

    W, H = 900, 430
    BG, CARD, ACCENT = (23, 33, 43), (31, 42, 55), (83, 184, 234)
    TXT, SUB, GREEN = (225, 230, 235), (140, 155, 170), (106, 191, 75)

    def _font(size: int, bold: bool = False):
        if bold:
            candidates = ["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf",
                          "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        else:
            candidates = ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf",
                          "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
        for c in candidates:
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                continue
        return ImageFont.load_default()

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 6], fill=ACCENT)
    d.rounded_rectangle([40, 36, W - 40, H - 36], radius=24, fill=CARD)

    d.text((80, 72), "PILOTOK · ЧЕК ОТПРАВКИ ПОДАРКА", font=_font(30, True), fill=ACCENT)
    d.text((80, 124), "✔ Подарок отправлен получателю", font=_font(34, True), fill=GREEN)
    d.line([80, 190, W - 80, 190], fill=(52, 66, 84), width=2)

    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    rows = [
        ("Получатель", handle_display),
        ("Подарок", gift_desc),
        ("Дата", now),
        ("Отправитель", seller or "PilotOK · авто-доставка"),
        ("Заказ Playerok", (deal_id[:16] + "…") if len(deal_id) > 16 else (deal_id or "—")),
    ]
    y = 216
    f_key, f_val = _font(24, True), _font(24)
    for k, v in rows:
        d.text((80, y), f"{k}:", font=f_key, fill=SUB)
        d.text((300, y), str(v)[:64], font=f_val, fill=TXT)
        y += 44
    d.text((80, H - 76), "Проверь подарок в Telegram · авто-доставка PilotOK", font=_font(20), fill=SUB)

    from io import BytesIO
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ── Хендлер события NEW_DEAL ──────────────────────────────────────────────────


async def _process_deal_flow(plbot, cfg: dict, deal, force: bool = False):
    """Конвейер сделки: сообщение → доставка → чек → подтверждение → отзыв → отчёт."""
    account = getattr(plbot, "account", None)
    deal_id = str(getattr(deal, "id", "") or "")
    buyer = str(getattr(getattr(deal, "user", None), "username", "") or "покупатель")
    chat = getattr(deal, "chat", None)
    chat_id = str(getattr(chat, "id", "") or "")
    item = getattr(deal, "item", None)
    item_name = str(getattr(item, "name", "") or "")

    done = cfg.get("done_deals") or []
    if not force and deal_id in done:
        return

    rows: list[list[str]] = []
    notes: list[str] = []

    # 1. Сообщение покупателю
    if cfg.get("message_to_buyer") and chat_id:
        text = str(cfg.get("buyer_text") or "").strip()
        if text:
            try:
                await asyncio.to_thread(plbot.send_message, chat_id, text)
                rows.append(["💬 Сообщение", "✅ отправлено"])
            except Exception as e:
                rows.append(["💬 Сообщение", "⚠️ не ушло"])
                notes.append("Сообщение: " + rm.esc(str(e)[:100]))
        else:
            rows.append(["💬 Сообщение", "⚠️ текст пустой"])
            notes.append("Задай текст сообщения в /autoreview → 💬")
    else:
        rows.append(["💬 Сообщение", "➖ выкл"])

    # 2. Доставка подарка (по правилу для товара или глобальный)
    delivery_ok = True
    delivery_meta: dict = {}
    if cfg.get("gift"):
        try:
            delivery_ok, delivery_err, delivery_meta = await asyncio.to_thread(
                _delivery_sync, plbot, cfg, deal_id, chat_id, item_name, buyer
            )
        except Exception as e:
            delivery_ok, delivery_err, delivery_meta = False, str(e)[:120], {}
        gift_used = delivery_meta.get("gift")
        if delivery_ok:
            _bump_daily(cfg, "delivered")
            res = delivery_meta.get("result") or {}
            handle_display = "@" + str(delivery_meta.get("handle") or "")
            left = res.get("stars_left")
            rows.append(["🎁 Подарок", "✅ → " + rm.esc(handle_display)
                         + (f" · остаток {left}★" if isinstance(left, int) else "")])
            notes.append(
                f"Получатель: {rm.esc(handle_display)} (ID {delivery_meta.get('resolved_id', '—')}) — "
                f"{'из комментария заказа' if delivery_meta.get('kind') == 'mention' else 'из чата заказа'}"
                + (f" · правило «{rm.esc(gift_used.get('rule', ''))}»" if (gift_used or {}).get("rule") else " · глобальный подарок")
            )
            # чек в чат заказа
            if cfg.get("proof") and chat_id:
                try:
                    png = await asyncio.to_thread(
                        _receipt_png, handle_display,
                        str(delivery_meta.get("resolved_username") or ""),
                        _gift_desc_params(gift_used, cfg), deal_id, tg_user.cached_username(),
                    )
                    caption = (
                        f"✅ Подарок {html.escape(_gift_desc_params(gift_used, cfg))} отправлен на {html.escape(handle_display)}. "
                        "Чек ниже 👇"
                    )
                    await asyncio.to_thread(account.send_message, chat_id, caption, images=[png])
                    rows.append(["🧾 Чек в заказ", "✅ отправлен"])
                except Exception as e:
                    rows.append(["🧾 Чек в заказ", "⚠️ не ушёл"])
                    notes.append("Чек: " + rm.esc(str(e)[:100]))
            else:
                rows.append(["🧾 Чек в заказ", "➖ выкл"])
        else:
            delivery_ok = False
            _bump_daily(cfg, "failed")
            if (delivery_meta or {}).get("blacklisted"):
                rows.append(["🎁 Подарок", "🚫 чёрный список"])
            else:
                rows.append(["🎁 Подарок", "⚠️ НЕ доставлен"])
            notes.append("Подарок: " + rm.esc(str(delivery_err)[:160]))
    else:
        rows.append(["🎁 Подарок", "➖ выкл"])

    # 3. Подтверждение сделки — только когда доставка выполнена/выключена
    if cfg.get("complete"):
        if cfg.get("gift") and not delivery_ok:
            rows.append(["✔️ Подтверждение", "⏸ ждёт доставку"])
            notes.append("Сделка НЕ подтверждена — покупатель должен получить подарок первым.")
        else:
            for attempt in range(3):
                try:
                    await asyncio.to_thread(account.update_deal, deal_id, ItemDealStatuses.SENT)
                    rows.append(["✔️ Подтверждение", "✅"])
                    activity_log.log_action("autoreview", f"сделка подтверждена {deal_id[:10]}")
                    break
                except Exception as e:
                    logger.warning("Подтверждение сделки %s (попытка %s/3): %s", deal_id, attempt + 1, e)
                    await asyncio.sleep(3)
            else:
                rows.append(["✔️ Подтверждение", "⚠️ не принято"])
                notes.append("Playerok не принял подтверждение за 3 попытки — подтверди вручную.")
    else:
        rows.append(["✔️ Подтверждение", "➖ выкл"])

    # 4. Отзыв
    if cfg.get("review"):
        review_text = str(cfg.get("review_text") or "")
        query = (
            "mutation createTestimonial($input: CreateTestimonialInput!) {"
            " createTestimonial(input: $input) { id __typename } }"
        )
        payload = {
            "query": query,
            "variables": {"input": {"dealId": deal_id, "rating": 5, "message": review_text}},
        }
        try:
            r = await asyncio.to_thread(
                account.request, "get", f"{account.base_url}/graphql", {"accept": "*/*"}, payload
            )
            if (r.json() or {}).get("errors"):
                raise RuntimeError(r.json()["errors"][0].get("message", "unknown"))
            rows.append(["⭐ Отзыв", "✅ отправлен"])
        except Exception:
            rows.append(["⭐ Отзыв", "⚠️ не принят"])
            notes.append(f"Отзыв не принят. Готовый текст: «{rm.esc(review_text)}»")
    else:
        rows.append(["⭐ Отзыв", "➖ выкл"])

    if not force:
        done.append(deal_id)
        cfg["done_deals"] = done[-DONE_DEALS_LIMIT:]
    _save_config(cfg)

    retry_btns = []
    if cfg.get("gift") and not delivery_ok and len(deal_id) <= RETRY_MAX_DEAL_ID:
        retry_btns.append(("🔁 Повторить доставку", RETRY_CB_PREFIX + deal_id))
    _notify_owner(
        "🎁 Авто-доставка заказа",
        [f"🛍 {rm.esc(item_name or '—')}", f"👤 @{rm.esc(buyer)}"],
        rows=rows, notes=notes, deal_id=deal_id, callback_buttons=retry_btns,
    )


async def on_new_deal(plbot, event):
    """Хендлер NEW_DEAL (вызывается ядром как handler(plbot, event))."""
    try:
        deal = getattr(event, "deal", None)
        if deal is None:
            return
        if plbot is None:
            try:
                from plbot.playerokbot import get_playerok_bot
                plbot = get_playerok_bot()
            except Exception:
                plbot = None
        if plbot is None or not getattr(plbot, "is_connected", False):
            return
        account = getattr(plbot, "account", None)
        if account is None:
            return
        # свою покупку не обрабатываем
        if getattr(getattr(deal, "user", None), "id", None) == getattr(account, "id", None):
            return

        cfg = _config()
        watch = cfg.get("watch") or []
        if not watch:
            return
        item_name = str(getattr(getattr(deal, "item", None), "name", "") or "")
        if not matches(item_name, watch):
            return
        await _process_deal_flow(plbot, cfg, deal)
    except Exception as e:
        logger.error("Ошибка в on_new_deal: %s", e)


# ── Telegram-интерфейс (/autoreview) ─────────────────────────────────────────

router = Router()

_STATUS = lambda flag: "🟢" if flag else "🔴"
_status_cache: dict = {"t": 0.0, "data": None}


def _session_status() -> dict:
    """status() с кэшем 60с, чтобы экраны не висли на сети."""
    now = time.time()
    if _status_cache["data"] is None or now - _status_cache["t"] > 60:
        try:
            _status_cache["data"] = tg_user.status()
        except Exception as e:
            _status_cache["data"] = {"ok": False, "username": "", "stars": 0, "error": str(e)[:100]}
        _status_cache["t"] = now
    return _status_cache["data"]


def _session_line() -> str:
    st = _session_status()
    if st.get("ok"):
        return f"✅ @{st.get('username') or '—'} · {st.get('stars', 0)}★"
    return f"❌ не подключена ({st.get('error') or '/tglogin'})"


def _screen_text(cfg) -> str:
    items = cfg.get("watch") or []
    items_txt = "\n".join(f"  • <code>{html.escape(w)}</code>" for w in items) if items else "  ❌ пока пусто"
    gift_line = html.escape(_gift_desc(cfg)) if cfg.get("gift_tg_id") else "не выбран"
    return (
        "🎁 <b>Авто-доставка заказов</b>\n\n"
        f"<b>Следим за товарами</b> (название или часть):\n{items_txt}\n\n"
        f"{_STATUS(cfg.get('message_to_buyer'))} 💬 сообщение покупателю\n"
        f"{_STATUS(cfg.get('complete'))} ✔️ подтверждение сделки\n"
        f"{_STATUS(cfg.get('review'))} ⭐ отзыв\n"
        f"{_STATUS(cfg.get('gift'))} 🎮 доставка подарка: {gift_line}\n"
        f"{_STATUS(cfg.get('proof'))} 🧾 чек в чат заказа\n\n"
        "💡 В описании товара попроси покупателя оставить его @юзернейм — "
        "плагин отправит ему подарок автоматически."
    )


def _screen_kb(cfg) -> InlineKeyboardMarkup:
    rows = []
    for i, w in enumerate(cfg.get("watch") or []):
        rows.append([_ib(f"🗑 {w[:32]}", f"autoreview_del_{i}")])
    rows.append([_ib("➕ Добавить товар", "autoreview_add", "🛍")])
    rows.append([
        _ib("💬 Сообщение", "autoreview_text", "💬"),
        _ib(f"{_STATUS(cfg.get('message_to_buyer'))}", "autoreview_toggle_message"),
        _ib("⭐ Отзыв", "autoreview_edit_review", "⭐"),
        _ib(f"{_STATUS(cfg.get('review'))}", "autoreview_toggle_review"),
    ])
    rows.append([_ib(f"{_STATUS(cfg.get('complete'))} Подтверждать", "autoreview_toggle_complete", "✔️")])
    rows.append([_ib(f"{_STATUS(cfg.get('gift'))} 🎮 Доставка подарка", "autoreview_gift_menu", "🎮")])
    rows.append([_ib("🧪 Тестовый прогон", "autoreview_dryrun", "🧪")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _gift_menu_text(cfg) -> str:
    gift_line = html.escape(_gift_desc(cfg)) if cfg.get("gift_tg_id") else "❌ не выбран"
    note = f"«{html.escape(str(cfg.get('gift_text')))[:100]}»" if cfg.get("gift_text") else "не задан"
    return (
        "🎮 <b>Доставка подарка</b>\n\n"
        "Купят товар → бот возьмёт @юзернейм из комментария заказа, разрешит его "
        "через твою Telegram-сессию и отправит подарок с ТВОЕГО аккаунта "
        "(списываются твои звёзды).\n\n"
        f"🔐 <b>Сессия:</b> {_session_line()}\n"
        f"🎁 <b>Подарок по умолчанию:</b> {gift_line}\n"
        f"📜 <b>Правил «товар → подарок»:</b> {len(cfg.get('gift_rules') or [])}\n"
        f"🚫 <b>Чёрный список:</b> {len(cfg.get('blacklist') or [])}\n"
        f"📝 <b>Текст к подарку:</b> {note}\n"
        f"{_STATUS(cfg.get('proof'))} <b>Чек в чат заказа</b>\n\n"
        "⚠️ Пополни звёзды на своём аккаунте — бот платит ими за подарок."
    )


def _gift_menu_kb(cfg) -> InlineKeyboardMarkup:
    st = _session_status()
    rows = []
    if st.get("ok"):
        rows.append([_ib(f"🔐 Сессия: @{st.get('username') or '—'} ✓", "autoreview_tg_status")])
        rows.append([_ib("🔓 Отключить сессию", "autoreview_tg_logout")])
    else:
        rows.append([_ib("🔐 Подключить Telegram-сессию", "autoreview_tg_login", "🔐")])
    rows.append([
        _ib(f"📜 Правила ({len(cfg.get('gift_rules') or [])})", "autoreview_rules", "📜"),
        _ib(f"🚫 Список ({len(cfg.get('blacklist') or [])})", "autoreview_black", "🚫"),
    ])
    rows.append([_ib("🎁 Выбрать подарок по умолчанию", "autoreview_gift_pick", "🎁")])
    rows.append([_ib("📝 Текст к подарку", "autoreview_gift_text", "📝")])
    rows.append([_ib(f"{_STATUS(cfg.get('proof'))} Чек в чат заказа", "autoreview_toggle_proof", "🧾")])
    rows.append([_ib(f"{_STATUS(cfg.get('gift'))} {'Включено' if cfg.get('gift') else 'Выключено'}", "autoreview_toggle_gift")])
    rows.append([_ib("⬅️ Назад", "autoreview_main", "⬅️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_main(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    try:
        await callback.message.edit_text(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        try:
            await callback.message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")
        except Exception:
            await callback.answer("❌ Не удалось показать экран", show_alert=True)


async def _render_gift_menu(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    try:
        await callback.message.edit_text(_gift_menu_text(cfg), reply_markup=_gift_menu_kb(cfg), parse_mode="HTML")
    except Exception:
        await callback.message.answer(_gift_menu_text(cfg), reply_markup=_gift_menu_kb(cfg), parse_mode="HTML")


@router.message(Command("autoreview"))
async def cmd_autoreview(message: Message, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    await message.reply(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "autoreview_main")
async def cb_main(callback: CallbackQuery, state: FSMContext):
    await _render_main(callback, state)
    await callback.answer()


@router.callback_query(F.data == "autoreview_add")
async def cb_add(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_item)
    await callback.message.answer(
        "🛍 Пришли название товара (или часть) одним сообщением.\n"
        "Например: <code>Мишка 50 звезд</code> — сработает на любой товар с этим текстом.",
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(AutoreviewStates.waiting_for_item, F.text)
async def msg_item(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw or len(raw) > MAX_ITEM_LEN:
        await message.reply(f"❌ Длина — до {MAX_ITEM_LEN} символов. Пришли ещё раз.")
        return
    cfg = _config()
    watch = cfg.setdefault("watch", [])
    if len(watch) >= MAX_ITEMS:
        await message.reply(f"❌ Максимум {MAX_ITEMS} товаров. Удали лишнюю кнопкой 🗑.")
        return
    if raw.lower() in (w.lower() for w in watch):
        await message.reply("❌ Такой товар уже в списке.")
        return
    watch.append(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"✅ Товар добавлен: <code>{html.escape(raw)}</code>", parse_mode="HTML")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data.startswith("autoreview_del_"))
async def cb_del(callback: CallbackQuery, state: FSMContext):
    try:
        idx = int(callback.data.rsplit("_", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("❌ Некорректный индекс", show_alert=True)
        return
    cfg = _config()
    watch = cfg.get("watch") or []
    if 0 <= idx < len(watch):
        removed = watch.pop(idx)
        _save_config(cfg)
        await callback.answer(f"🗑 Удалено: {removed[:40]}")
    await _render_main(callback, state)


@router.callback_query(F.data == "autoreview_text")
async def cb_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_text)
    await callback.message.answer(
        f"💬 Пришли сообщение покупателю ({MIN_TEXT_LEN}–{MAX_TEXT_LEN} символов).",
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "autoreview_edit_review")
async def cb_edit_review(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_review_text)
    await callback.message.answer(
        f"⭐ Пришли текст отзыва ({MIN_TEXT_LEN}–{MAX_TEXT_LEN} символов).",
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(AutoreviewStates.waiting_for_text, F.text)
async def msg_text(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if len(raw) < MIN_TEXT_LEN or len(raw) > MAX_TEXT_LEN:
        await message.reply(f"❌ Длина — {MIN_TEXT_LEN}–{MAX_TEXT_LEN} символов. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["buyer_text"] = raw
    _save_config(cfg)
    await state.set_state(None)
    await message.reply("✅ Сообщение покупателю сохранено")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.message(AutoreviewStates.waiting_for_review_text, F.text)
async def msg_review_text(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if len(raw) < MIN_TEXT_LEN or len(raw) > MAX_TEXT_LEN:
        await message.reply(f"❌ Длина — {MIN_TEXT_LEN}–{MAX_TEXT_LEN} символов. Пришли ещё раз.")
        return
    cfg = _config()
    cfg["review_text"] = raw
    _save_config(cfg)
    await state.set_state(None)
    await message.reply("✅ Текст отзыва сохранён")
    await message.answer(_screen_text(cfg), reply_markup=_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "autoreview_toggle_message")
async def cb_toggle_message(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["message_to_buyer"] = not bool(cfg.get("message_to_buyer"))
    _save_config(cfg)
    await callback.answer("Сообщение: " + _STATUS(cfg["message_to_buyer"]))
    await _render_main(callback, state)


@router.callback_query(F.data == "autoreview_toggle_complete")
async def cb_toggle_complete(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["complete"] = not bool(cfg.get("complete"))
    _save_config(cfg)
    await callback.answer("Подтверждение: " + _STATUS(cfg["complete"]))
    await _render_main(callback, state)


@router.callback_query(F.data == "autoreview_toggle_review")
async def cb_toggle_review(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["review"] = not bool(cfg.get("review"))
    _save_config(cfg)
    await callback.answer("Отзыв: " + _STATUS(cfg["review"]))
    await _render_main(callback, state)


@router.callback_query(F.data == "autoreview_gift_menu")
async def cb_gift_menu(callback: CallbackQuery, state: FSMContext):
    await _render_gift_menu(callback, state)
    await callback.answer()


@router.callback_query(F.data == "autoreview_toggle_gift")
async def cb_toggle_gift(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    if not cfg.get("gift_tg_id"):
        await callback.answer("Сначала выбери подарок 🎁", show_alert=True)
        return
    cfg["gift"] = not bool(cfg.get("gift"))
    _save_config(cfg)
    await callback.answer("Доставка: " + _STATUS(cfg["gift"]))
    await _render_gift_menu(callback, state)


@router.callback_query(F.data == "autoreview_toggle_proof")
async def cb_toggle_proof(callback: CallbackQuery, state: FSMContext):
    cfg = _config()
    cfg["proof"] = not bool(cfg.get("proof"))
    _save_config(cfg)
    await callback.answer("Чек: " + _STATUS(cfg["proof"]))
    await _render_gift_menu(callback, state)


@router.callback_query(F.data == "autoreview_gift_text")
async def cb_gift_text(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_gift_text)
    await callback.message.answer(
        f"📝 Пришли текст, который получатель увидит вместе с подарком (до {MAX_GIFT_TEXT_LEN} символов).\n"
        "Например: <code>Спасибо за покупку на Playerok!</code>",
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(AutoreviewStates.waiting_for_gift_text, F.text)
async def msg_gift_text(message: Message, state: FSMContext):
    raw = (message.text or "").strip()[:MAX_GIFT_TEXT_LEN]
    cfg = _config()
    cfg["gift_text"] = raw
    _save_config(cfg)
    await state.set_state(None)
    await message.reply("✅ Текст к подарку сохранён")
    await message.answer(_gift_menu_text(cfg), reply_markup=_gift_menu_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "autoreview_gift_pick")
async def cb_gift_pick(callback: CallbackQuery, state: FSMContext):
    """Каталог подарков Telegram (страница 0)."""
    await _render_catalog(callback, state, 0)


@router.callback_query(F.data.startswith("autoreview_giftmore_"))
async def cb_gift_more(callback: CallbackQuery, state: FSMContext):
    try:
        offset = int(callback.data.rsplit("_", 1)[1])
    except (ValueError, IndexError):
        offset = 0
    await _render_catalog(callback, state, offset)


async def _render_catalog(callback: CallbackQuery, state: FSMContext, offset: int):
    await state.set_state(None)
    try:
        gifts = await asyncio.to_thread(tg_user.list_gifts)
    except TgUserError as e:
        await callback.answer(f"🎁 {e}", show_alert=True)
        return
    except Exception as e:
        await callback.answer(f"🎁 Ошибка каталога: {str(e)[:80]}", show_alert=True)
        return
    if not gifts:
        await callback.answer("Каталог пуст — Telegram не отдал подарки", show_alert=True)
        return

    page = gifts[offset:offset + GIFT_PAGE]
    rows = []
    for g in page:
        label = f"{g['emoji']} · {g['star_count']}★"
        rows.append([_ib(label, f"autoreview_giftsel_{g['id']}_{g['star_count']}_{g['emoji']}")])
    nav = []
    if offset + GIFT_PAGE < len(gifts):
        nav.append(_ib("Ещё ⬇️", f"autoreview_giftmore_{offset + GIFT_PAGE}"))
    nav.append(_ib("⬅️ Назад", "autoreview_gift_menu", "⬅️"))
    rows.append(nav)

    text = (
        "🎁 <b>Какой подарок дарить покупателям</b>\n\n"
        "Цена — в звёздах с твоего аккаунта. Эмодзи помогает узнать подарок.\n"
        f"Каталог Telegram: {len(gifts)} подарков."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    try:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        await callback.message.answer(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("autoreview_giftsel_"))
async def cb_gift_sel(callback: CallbackQuery, state: FSMContext):
    try:
        _, _, gid, star, emoji = callback.data.split("_", 4)
        gid_i, star_i = int(gid), int(star)
        emoji_s = emoji[:8] or "🎁"
    except (ValueError, IndexError):
        await callback.answer("❌ Не удалось разобрать подарок", show_alert=True)
        return
    cfg = _config()
    state_now = await state.get_state()
    if state_now == AutoreviewStates.waiting_for_rule_gift:
        data = await state.get_data()
        match = str(data.get("rule_match") or "").strip()
        rules = cfg.setdefault("gift_rules", [])
        if not match or len(rules) >= MAX_RULES:
            await callback.answer("Ошибка правила — попробуй заново", show_alert=True)
            await state.set_state(None)
            await _render_gift_menu(callback, state)
            return
        rules.append({"match": match, "gift_tg_id": gid_i, "gift_star_count": star_i, "gift_emoji": emoji_s, "gift_text": ""})
        _save_config(cfg)
        await state.set_state(None)
        await callback.answer(f"Правило создано: {emoji_s} · {star_i}★")
        await _render_rules(callback, state)
        return
    cfg["gift_tg_id"] = gid_i
    cfg["gift_star_count"] = star_i
    cfg["gift_emoji"] = emoji_s
    _save_config(cfg)
    await callback.answer(f"Выбрано: {emoji_s} · {star_i}★")
    await _render_gift_menu(callback, state)


@router.callback_query(F.data == "autoreview_tg_status")
async def cb_tg_status(callback: CallbackQuery, state: FSMContext):
    _status_cache["t"] = 0.0  # сброс кэша — свежий статус
    st = await asyncio.to_thread(_session_status)
    if st.get("ok"):
        await callback.answer(f"✅ @{st.get('username')} · {st.get('stars', 0)}★ на аккаунте", show_alert=True)
    else:
        await callback.answer(f"❌ {st.get('error')}", show_alert=True)
    await _render_gift_menu(callback, state)


@router.callback_query(F.data == "autoreview_tg_logout")
async def cb_tg_logout(callback: CallbackQuery, state: FSMContext):
    await asyncio.to_thread(tg_user.reset_client)
    await asyncio.to_thread(tg_user.clear_credentials)
    _status_cache["t"] = 0.0
    await callback.answer("🔓 Сессия отключена")
    await _render_gift_menu(callback, state)


# ── Вход по Telegram-сессии (/tglogin) ───────────────────────────────────────


async def _start_login_flow(target: Message | CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_api_id)
    text = (
        "🔐 <b>Подключение Telegram-сессии</b>\n\n"
        "Сессия нужна, чтобы дарить подарки от твоего аккаунта.\n\n"
        "1️⃣ Пришли <b>api_id</b> — число.\n"
        "Где взять: Telegram → my.telegram.org → API development tools "
        "(создай приложение, если его нет — 2 минуты).\n\n"
        "❌ Отмена: /autoreview"
    )
    msg = target.message if isinstance(target, CallbackQuery) else target
    await (msg.answer if isinstance(target, CallbackQuery) else msg.reply)(text, parse_mode="HTML")
    if isinstance(target, CallbackQuery):
        await target.answer()


@router.callback_query(F.data == "autoreview_tg_login")
async def cb_tg_login(callback: CallbackQuery, state: FSMContext):
    await _start_login_flow(callback, state)


@router.message(Command("tglogin"))
async def cmd_tg_login(message: Message, state: FSMContext):
    await _start_login_flow(message, state)


@router.message(AutoreviewStates.waiting_for_api_id, F.text)
async def msg_api_id(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.reply("❌ api_id — просто число. Пришли ещё раз (или /autoreview для отмены).")
        return
    await state.update_data(api_id=int(raw))
    await state.set_state(AutoreviewStates.waiting_for_api_hash)
    await message.reply(
        "2️⃣ Пришли <b>api_hash</b> — длинную строку из 32 символов (там же, под api_id).",
        parse_mode="HTML"
    )


@router.message(AutoreviewStates.waiting_for_api_hash, F.text)
async def msg_api_hash(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not 16 <= len(raw) <= 64:
        await message.reply("❌ api_hash — строка ~32 символа. Пришли ещё раз.")
        return
    await state.update_data(api_hash=raw)
    await state.set_state(AutoreviewStates.waiting_for_phone)
    await message.reply(
        "3️⃣ Пришли <b>твой номер телефона</b> в формате <code>+79991234567</code>.\n"
        "В Telegram придёт код подтверждения.",
        parse_mode="HTML"
    )


@router.message(AutoreviewStates.waiting_for_phone, F.text)
async def msg_phone(message: Message, state: FSMContext):
    raw = (message.text or "").strip().replace(" ", "").replace("(", "").replace(")", "").replace("-", "")
    if not re.fullmatch(r"\+?\d{8,15}", raw):
        await message.reply("❌ Формат: +79991234567. Пришли ещё раз.")
        return
    data = await state.get_data()
    await message.answer("⏳ Отправляю код в Telegram…")
    try:
        await asyncio.to_thread(tg_user.login_start, data.get("api_id"), data.get("api_hash"), raw)
    except TgUserError as e:
        await state.set_state(None)
        await message.reply(f"❌ Вход не начат: {html.escape(str(e))}")
        return
    await state.update_data(phone=raw)
    await state.set_state(AutoreviewStates.waiting_for_code)
    await message.reply("4️⃣ Код отправлен в Telegram. Пришли его сюда (только цифры).")


@router.message(AutoreviewStates.waiting_for_code, F.text)
async def msg_code(message: Message, state: FSMContext):
    raw = (message.text or "").strip().replace(" ", "")
    if not raw:
        return
    await message.answer("⏳ Проверяю код…")
    try:
        result = await asyncio.to_thread(tg_user.login_code, raw)
    except TgUserError as e:
        await state.set_state(None)
        await message.reply(f"❌ {html.escape(str(e))}")
        return
    if result == "password":
        await state.set_state(AutoreviewStates.waiting_for_password)
        await message.reply("🔒 На аккаунте включена двухфакторка. Пришли пароль 2FA.")
        return
    await _finish_login_ok(message, state)


@router.message(AutoreviewStates.waiting_for_password, F.text)
async def msg_password(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    await message.answer("⏳ Проверяю пароль…")
    try:
        await asyncio.to_thread(tg_user.login_password, raw)
    except TgUserError as e:
        await state.set_state(None)
        await message.reply(f"❌ {html.escape(str(e))}")
        return
    await _finish_login_ok(message, state)


async def _finish_login_ok(message: Message, state: FSMContext):
    await state.set_state(None)
    _status_cache["t"] = 0.0
    st = await asyncio.to_thread(_session_status)
    if st.get("ok"):
        text = (
            f"✅ <b>Telegram-сессия подключена!</b>\n\n"
            f"👤 Аккаунт: @{st.get('username') or '—'}\n"
            f"⭐ Звёзды на аккаунте: {st.get('stars', 0)}★\n\n"
            "Теперь выбери подарок: /autoreview → 🎮 Доставка → 🎁 Выбрать.\n"
            "Не хватает звёзд? Пополни их в Telegram (профиль → звёзды → пополнить)."
        )
    else:
        text = f"✅ Сессия сохранена, но проверка не прошла: {html.escape(str(st.get('error') or ''))}"
    await message.reply(text, parse_mode="HTML")


# ── Тестовый прогон ──────────────────────────────────────────────────────────


@router.callback_query(F.data == "autoreview_dryrun")
async def cb_dryrun(callback: CallbackQuery, state: FSMContext):
    """🧪 Тестовый прогон: что произойдёт при покупке — БЕЗ отправок и списаний."""
    cfg = _config()
    lines = ["🧪 <b>Тестовый прогон</b>\n"]
    watch = cfg.get("watch") or []
    lines.append(
        "🛍 Товаров: " + str(len(watch))
        + (": " + ", ".join(f"<code>{html.escape(w)}</code>" for w in watch) if watch else "")
    )
    lines.append(
        f"{_STATUS(cfg.get('message_to_buyer'))} сообщение · {_STATUS(cfg.get('complete'))} подтверждение · "
        f"{_STATUS(cfg.get('review'))} отзыв · {_STATUS(cfg.get('gift'))} доставка"
    )
    if cfg.get("gift"):
        st = _session_status()
        if not st.get("ok"):
            lines.append(f"🔐 Сессия: ❌ {st.get('error')} — доставать будет нечем, подключи /tglogin")
        else:
            lines.append(f"🔐 Сессия: ✅ @{st.get('username')} · {st.get('stars', 0)}★")
        if cfg.get("gift_tg_id"):
            lines.append(f"🎁 Подарок: {html.escape(_gift_desc(cfg))}")
            if st.get("ok"):
                stars = int(st.get("stars", 0) or 0)
                price = int(cfg.get("gift_star_count") or 0)
                if price and stars < price:
                    lines.append(f"⚠️ Звёзд не хватает: нужно {price}★, есть {stars}★ — пополни!")
                elif price:
                    lines.append(f"⭐ Хватает на {stars // price} таких подарков")
            lines.append("📝 Текст: " + (f"«{html.escape(str(cfg.get('gift_text')))[:80]}»" if cfg.get("gift_text") else "не задан"))
        else:
            lines.append("🎁 Подарок: ❌ не выбран — нажми 🎮 Доставка → 🎁 Выбрать")
        demo = "мой тг @ivan_petrov, оплата 150р"
        found = extract_handle(demo)
        lines.append(
            "\n<i>Пример разбора комментария:</i>\n"
            f"«{demo}» → юз: <b>@{(found or ('', ''))[1] or 'не найден'}</b> ✓"
        )
    plbot = None
    try:
        from plbot.playerokbot import get_playerok_bot
        plbot = get_playerok_bot()
    except Exception:
        pass
    connected = plbot is not None and getattr(plbot, "is_connected", False)
    lines.append("\n" + ("🟢 Playerok подключён" if connected else "🔴 Playerok не подключён — включи сессию в настройках"))
    await callback.message.answer("\n".join(lines), parse_mode="HTML")
    await callback.answer()


# ── Правила «товар → подарок» ────────────────────────────────────────────────


def _rules_screen_text(cfg) -> str:
    rules = cfg.get("gift_rules") or []
    if rules:
        items = "\n".join(
            f"  {html.escape(str(r.get('gift_emoji') or '🎁'))} {r.get('gift_star_count', 0)}★ ← «{html.escape(str(r.get('match') or '')[:30])}»"
            for r in rules
        )
    else:
        items = "  ❌ правил нет — все покупки получают подарок по умолчанию"
    return (
        "📜 <b>Правила «товар → подарок»</b>\n\n"
        f"{items}\n\n"
        "Товар в названии совпал → дарится подарок ИЗ ПРАВИЛА. "
        "Не совпал ни с одним → подарок по умолчанию."
    )


def _rules_screen_kb(cfg) -> InlineKeyboardMarkup:
    rows = [[_ib(f"🗑 {str(r.get('match') or '')[:24]} → {r.get('gift_star_count', 0)}★", f"autoreview_rule_del_{i}")]
            for i, r in enumerate(cfg.get("gift_rules") or [])]
    rows.append([_ib("➕ Создать правило", "autoreview_rule_add", "➕")])
    rows.append([_ib("⬅️ К доставке", "autoreview_gift_menu", "⬅️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_rules(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    try:
        await callback.message.edit_text(_rules_screen_text(cfg), reply_markup=_rules_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        await callback.message.answer(_rules_screen_text(cfg), reply_markup=_rules_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "autoreview_rules")
async def cb_rules(callback: CallbackQuery, state: FSMContext):
    await _render_rules(callback, state)
    await callback.answer()


@router.callback_query(F.data == "autoreview_rule_add")
async def cb_rule_add(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_rule_match)
    await callback.message.answer(
        "📜 Пришли ЧАСТЬ названия товара для правила.\n"
        "Например: <code>Мишка 50</code> — сработает на «Мишка 50 звезд».",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(AutoreviewStates.waiting_for_rule_match, F.text)
async def msg_rule_match(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw or len(raw) > MAX_RULE_MATCH_LEN:
        await message.reply(f"❌ Длина — до {MAX_RULE_MATCH_LEN} символов. Пришли ещё раз.")
        return
    cfg = _config()
    if len(cfg.get("gift_rules") or []) >= MAX_RULES:
        await state.set_state(None)
        await message.reply(f"❌ Максимум {MAX_RULES} правил. Удали лишнее.")
        await message.answer(_rules_screen_text(cfg), reply_markup=_rules_screen_kb(cfg), parse_mode="HTML")
        return
    await state.update_data(rule_match=raw)
    await state.set_state(AutoreviewStates.waiting_for_rule_gift)
    await message.reply("✅ Записал. Теперь выбери подарок в каталоге 👇")
    try:
        gifts = await asyncio.to_thread(tg_user.list_gifts)
    except Exception as e:
        await message.answer(f"❌ Каталог недоступен: {html.escape(str(e)[:80])}. Сессия подключена? (/tglogin)")
        await state.set_state(None)
        return
    page = gifts[:GIFT_PAGE]
    rows = [[_ib(f"{g['emoji']} · {g['star_count']}★", f"autoreview_giftsel_{g['id']}_{g['star_count']}_{g['emoji']}")] for g in page]
    nav = []
    if GIFT_PAGE < len(gifts):
        nav.append(_ib("Ещё ⬇️", f"autoreview_giftmore_{GIFT_PAGE}"))
    nav.append(_ib("❌ Отмена", "autoreview_rules", "❌"))
    rows.append(nav)
    await message.answer(
        f"🎁 Подарок для правила «<code>{html.escape(raw)}</code>»:",
        parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("autoreview_rule_del_"))
async def cb_rule_del(callback: CallbackQuery, state: FSMContext):
    try:
        idx = int(callback.data.rsplit("_", 1)[1])
    except (ValueError, IndexError):
        idx = -1
    cfg = _config()
    rules = cfg.get("gift_rules") or []
    if 0 <= idx < len(rules):
        removed = rules.pop(idx)
        _save_config(cfg)
        await callback.answer(f"🗑 Правило удалено: {str(removed.get('match') or '')[:30]}")
    await _render_rules(callback, state)


# ── Чёрный список ────────────────────────────────────────────────────────────


def _black_screen_text(cfg) -> str:
    bl = cfg.get("blacklist") or []
    items = "\n".join(f"  🚫 @{html.escape(str(b)[:26])}" for b in bl) if bl else "  ❌ пусто — дарим всем"
    return (
        "🚫 <b>Чёрный список покупателей</b>\n\n"
        f"{items}\n\n"
        "Покупателю из списка подарок НЕ отправляется и сделка НЕ подтверждается — "
        "разберёшься руками. Пришли юз точно как в Telegram."
    )


def _black_screen_kb(cfg) -> InlineKeyboardMarkup:
    rows = [[_ib(f"🗑 @{str(b)[:26]}", f"autoreview_black_del_{i}")] for i, b in enumerate(cfg.get("blacklist") or [])]
    rows.append([_ib("➕ Добавить юз", "autoreview_black_add", "➕")])
    rows.append([_ib("⬅️ К доставке", "autoreview_gift_menu", "⬅️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_black(callback: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    cfg = _config()
    try:
        await callback.message.edit_text(_black_screen_text(cfg), reply_markup=_black_screen_kb(cfg), parse_mode="HTML")
    except Exception:
        await callback.message.answer(_black_screen_text(cfg), reply_markup=_black_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data == "autoreview_black")
async def cb_black(callback: CallbackQuery, state: FSMContext):
    await _render_black(callback, state)
    await callback.answer()


@router.callback_query(F.data == "autoreview_black_add")
async def cb_black_add(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AutoreviewStates.waiting_for_black_add)
    await callback.message.answer("🚫 Пришли юзернейм покупателя (можно с @ или без).", parse_mode="HTML")
    await callback.answer()


@router.message(AutoreviewStates.waiting_for_black_add, F.text)
async def msg_black_add(message: Message, state: FSMContext):
    raw = (message.text or "").strip().lstrip("@")
    if not raw or len(raw) > MAX_BLACKLIST_LEN:
        await message.reply(f"❌ Юз — до {MAX_BLACKLIST_LEN} символов. Пришли ещё раз.")
        return
    cfg = _config()
    bl = cfg.setdefault("blacklist", [])
    if len(bl) >= MAX_BLACKLIST:
        await message.reply(f"❌ Максимум {MAX_BLACKLIST} записей.")
        return
    if raw.lower() in (str(b).lower() for b in bl):
        await message.reply("❌ Уже в списке.")
        return
    bl.append(raw)
    _save_config(cfg)
    await state.set_state(None)
    await message.reply(f"🚫 Добавлен: @{html.escape(raw)}")
    await message.answer(_black_screen_text(cfg), reply_markup=_black_screen_kb(cfg), parse_mode="HTML")


@router.callback_query(F.data.startswith("autoreview_black_del_"))
async def cb_black_del(callback: CallbackQuery, state: FSMContext):
    try:
        idx = int(callback.data.rsplit("_", 1)[1])
    except (ValueError, IndexError):
        idx = -1
    cfg = _config()
    bl = cfg.get("blacklist") or []
    if 0 <= idx < len(bl):
        removed = bl.pop(idx)
        _save_config(cfg)
        await callback.answer(f"Убран: @{removed[:24]}")
    await _render_black(callback, state)


# ── Повтор доставки ──────────────────────────────────────────────────────────


@router.callback_query(F.data.startswith(RETRY_CB_PREFIX))
async def cb_retry_delivery(callback: CallbackQuery, state: FSMContext):
    """🔁 Повторить доставку по сделке из отчёта об ошибке."""
    deal_id = callback.data[len(RETRY_CB_PREFIX):]
    if not deal_id or len(deal_id) > RETRY_MAX_DEAL_ID:
        await callback.answer("❌ Некорректная сделка", show_alert=True)
        return
    await callback.answer("🔁 Повторяю доставку…")
    try:
        from plbot.playerokbot import get_playerok_bot
        plbot = get_playerok_bot()
    except Exception:
        plbot = None
    if plbot is None or not getattr(plbot, "is_connected", False):
        await callback.message.answer("🔴 Нет подключения к Playerok — включи сессию и повтори")
        return
    account = getattr(plbot, "account", None)
    if account is None:
        return
    try:
        deal = await asyncio.to_thread(account.get_deal, deal_id)
    except Exception as e:
        await callback.message.answer(f"❌ Сделка не найдена: {html.escape(str(e)[:80])}")
        return
    cfg = _config()
    done = cfg.get("done_deals") or []
    if deal_id in done:
        done.remove(deal_id)
        cfg["done_deals"] = done
        _save_config(cfg)
    await _process_deal_flow(plbot, cfg, deal, force=True)


PLAYEROK_EVENT_HANDLERS = {EventTypes.NEW_DEAL: [on_new_deal]}
TELEGRAM_BOT_ROUTERS = [router]
BOT_COMMANDS = [
    {"command": "autoreview", "description": "Авто-доставка заказов: товары и действия"},
    {"command": "tglogin", "description": "Подключить Telegram-сессию для дарения"},
]
