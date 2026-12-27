# -*- coding: utf-8 -*-
"""💎 Paywall PilotOK: тарифы, оплата криптой, ввод кода активации."""
import html
import textwrap

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, grid_card

FREE_FEATURES = (
    "Меню, сделки, чаты, товары, статистика, "
    "уведомления, кошелёк, логи"
)
PREMIUM_FEATURES = "авто-поднятие · авто-восстановление · авто-подтверждение · автоответ · пресеты"


def _license_cfg() -> dict:
    try:
        from core.license import load_license_settings

        return load_license_settings()
    except Exception:
        return {"support": "@back1ln", "prices": {}}


def paywall_text(feature: str = None):
    """Экран подписки: что бесплатно, что в Premium, тарифы-карточкой."""
    cfg = _license_cfg()
    prices = cfg.get("prices") or {}
    support = cfg.get("support") or "@back1ln"

    from datetime import datetime

    try:
        from core.license import remaining_days, until_str

        left = f"({until_str()}, осталось {remaining_days()} дн.)"
    except Exception:
        left = ""

    title = "💎 <b>PilotOK Premium</b>"
    if feature:
        title += f"\\n«{html.escape(feature)}» — функция Premium"
    caption = (
        f"{title}\\n\\n"
        f"✅ <b>Навсегда бесплатно:</b> {FREE_FEATURES}\\n"
        f"💎 <b>Premium:</b> {PREMIUM_FEATURES}\\n\\n"
        "Оплата криптой (TON / USDT). После оплаты напишите "
        f"<b>{html.escape(support)}</b> — получите код активации."
        + (f"\\n\\n🎟 Ваша подписка: {left}" if left else "")
        + "\\n\\nВыберите действие ↓"
    )

    rows = [[str(term), str(price)] for term, price in prices.items()]
    blocks = []
    if rows:
        blocks.append(grid_card(header=("Срок", "Цена"), columns=(1.0, 1.0), rows=rows))
    try:
        img = render_cards(blocks) if blocks else None
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    if rows:
        caption += "\\n\\n" + "\\n".join(f"• {t} — {p}" for t, p in rows)
    return caption


def paywall_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💠 Оплатить криптой", callback_data="pay_crypto")],
        [InlineKeyboardButton(text="🔑 Ввести код активации", callback_data="pay_enter_code")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuPagination(page=0).pack())],
    ])


def pay_crypto_text():
    cfg = _license_cfg()
    support = html.escape(cfg.get("support") or "@back1ln")
    ton = html.escape(str(cfg.get("ton_wallet") or "— (владелец заполнит)"))
    usdt = html.escape(str(cfg.get("usdt_wallet") or "— (владелец заполнит)"))
    caption = (
        "💠 <b>Оплата подписки криптой</b>\\n\\n"
        "<b>1.</b> Переведите сумму за нужный срок:\\n"
        f"{'  '.join('· ' + html.escape(t) + ' — ' + html.escape(str(p)) for t, p in (cfg.get('prices') or {}).items())}\\n\\n"
        f"<b>2. Кошельки:</b>\\n"
        f"💎 TON: <code>{ton}</code>\\n"
        f"💵 USDT: <code>{usdt}</code>\\n\\n"
        f"<b>3.</b> Напишите <b>{support}</b> — пришлите хеш перевода, получите код активации и введите его здесь."
    )
    return caption


def pay_crypto_kb():
    cfg = _license_cfg()
    support = str(cfg.get("support") or "@back1ln").lstrip("@")
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"💬 Написать {cfg.get('support') or '@back1ln'}", url=f"https://t.me/{support}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="paywall")],
    ])
