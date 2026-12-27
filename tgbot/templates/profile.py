import html
import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from datetime import datetime
from urllib.parse import quote

from plbot.placeholders import PROFILE_URL

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


def _bot_stats_block() -> list:
    """Выручка и популярный товар из статистики бота (plbot/stats.py), «за всё время».
    Это продажи, которые бот видел, пока был запущен, — не вся история аккаунта.
    Возвращает пары (label, value) для карточки."""
    try:
        from plbot.stats import get_stats, summarize_days
        from .stats import _money, top_item_text

        stats = get_stats()
        if stats is None:
            return [("💵 Выручка за время работы", "—"), ("🔥 Топ товар", "—")]
        revenue = getattr(stats, "sales_total_sum", 0.0)
        summary = summarize_days(sorted((getattr(stats, "daily", None) or {}).keys()))
        top = summary.get("top_item") or {}
        top_name = str(top.get("name") or "—")
        top_count = top.get("count")
        top_line = top_name if not top_count else f"{top_name} ({top_count} шт.)"
        return [("💵 Выручка за время работы", f"{_money(revenue)}₽"), ("🔥 Топ товар", top_line)]
    except Exception:
        return [("💵 Выручка за время работы", "не удалось получить")]


def profile_text():
    from plbot.playerokbot import get_playerok_bot
    
    plbot = get_playerok_bot()
    
    # Проверяем, подключен ли аккаунт
    if not plbot or not plbot.is_connected or not plbot.playerok_account:
        return textwrap.dedent("""
            ❌ <b>Не удалось подключиться к аккаунту</b>
            
            Playerok аккаунт недоступен. Проверьте настройки:
            
            ⚙️ <b>Настройки</b> → <b>🔑 Аккаунт</b>
            
            Убедитесь что указаны корректные:
            • Токен
            • User Agent
            • Прокси (если используется)
            
            После изменения настроек используйте /restart
        """)
    
    acc = plbot.playerok_account.get()
    profile = getattr(acc, "profile", None)

    def _n(value) -> int | float:
        return value or 0

    def _f(obj, *path):
        """Безопасно достаёт вложенное поле: Playerok иногда отдаёт блоки профиля как null."""
        for name in path:
            obj = getattr(obj, name, None)
            if obj is None:
                return None
        return obj

    balance = _f(profile, "balance")
    if balance is None:
        # В ответе `user` баланса может не быть (например, сразу после входа) —
        # берём его отдельным лёгким запросом.
        try:
            balance = acc.get_balance()
        except Exception:
            balance = None

    def _counter(*path) -> tuple:
        """(всего, завершено) или (None, None), если Playerok не прислал этот блок.
        Отсутствие данных нельзя показывать как 0 — это выглядит как «нет продаж»."""
        block = _f(profile, "stats", *path)
        total = _f(block, "total")
        if total is None:
            return None, None
        return total, _n(_f(block, "finished"))

    def _stat_line(title: str, total, finished, finished_label: str, active: bool) -> str:
        if total is None:
            return f"{title} — <i>(Playerok не прислал статистику)</i>"
        extra = f"активных: {max(total - finished, 0)}" if active else f"{finished_label}: {finished}"
        return f"{title} {total} ({extra})"


    sales_total, sales_finished = _counter("deals", "outgoing")
    purchases_total, purchases_finished = _counter("deals", "incoming")
    items_total, items_finished = _counter("items")

    bot_stats_block = _bot_stats_block()

    raw_username = _f(profile, "username") or getattr(acc, "username", None) or ""
    username = html.escape(str(raw_username))
    profile_url = html.escape(PROFILE_URL.format(quote(str(raw_username), safe="")), quote=True)
    user_id = html.escape(str(_f(profile, "id") or getattr(acc, "id", None) or "—"))
    email = html.escape(str(_f(profile, "email") or getattr(acc, "email", None) or "—"))
    reviews_count = _n(_f(profile, "reviews_count"))
    rating = _f(profile, "rating")
    rating = rating if rating is not None else "—"

    if balance is not None:
        pending_total = _n(_f(balance, "pending_income")) + _n(_f(balance, "frozen"))
        balance_pairs = [
            ("💰 Всего", f"{_n(_f(balance, 'value'))}₽"),
            ("👜 Доступно", f"{_n(_f(balance, 'available'))}₽"),
            ("⌛ Ожидает поступления", f"{pending_total}₽"),
        ]
    else:
        balance_pairs = [("💰 Всего", "не удалось получить")]

    created_raw = _f(profile, "created_at") or getattr(acc, "created_at", None)
    try:
        created = datetime.fromisoformat(str(created_raw).replace("Z", "+00:00")).strftime("%d.%m.%Y %H:%M:%S")
    except Exception:
        created = "—"

    caption = (
        f'👤 <b>Профиль <a href="{profile_url}">{username}</a></b>\n\n'
        "Выберите действие ↓"
    )
    blocks = [
        kv_card("🪪", "Аккаунт", [
            ("🆔 ID", user_id),
            ("📪 Email", email),
            ("💬 Отзывы", f"{reviews_count} · ⭐ {rating}"),
            ("📅 Регистрация", created),
        ]),
        kv_card("👛", "Баланс", balance_pairs),
        kv_card("🤖", "Бот видел продаж", bot_stats_block),
    ]
    try:
        from .table_render import render_cards as _rc, RichText as _rt, kv_card as _kv

        img = _rc(blocks)
        if img:
            return _rt(caption, img)
    except Exception:
        pass
    # Fallback без Pillow
    return (
        caption + "\n\n"
        "<b>🪪 Аккаунт</b>\n"
        "<blockquote>🆔 ID: " + user_id + "\n📪 Email: " + email
        + "\n💬 Отзывы: " + str(reviews_count) + " · ⭐ " + str(rating)
        + "\n📅 Регистрация: " + created + "</blockquote>\n\n"
        + "<b>👛 Баланс</b>\n<blockquote>"
        + "\n".join(f"{a}: {b}" for a, b in balance_pairs)
        + "</blockquote>\n\n"
        + "<b>🤖 Статистика бота</b>\n<blockquote>"
        + "\n".join(f"{a}: {b}" for a, b in bot_stats_block)
        + "</blockquote>"
    )


def profile_kb():
    from .menu import _ib
    rows = [
        [
            _ib("👛 Кошелёк", calls.WithdrawAction(action="open").pack(), "💰"),
            _ib("⭐ Отзывы", calls.ReviewsAction(action="refresh").pack(), "⭐"),
        ],

    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb
