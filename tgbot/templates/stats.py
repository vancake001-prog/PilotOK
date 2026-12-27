import textwrap
from datetime import datetime
from html import escape

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett
from plbot.stats import (
    CHART_METRICS,
    chart_period_total,
    daily_values,
    get_stats,
    period_days,
    render_daily_chart,
    summarize_days,
)

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


# Кэш баланса, чтобы открытие статистики не било сетевым запросом каждый раз.
_BALANCE_CACHE: dict = {"total": "н/д", "available": "н/д", "at": 0.0}
_BALANCE_CACHE_TTL = 60  # секунд


def _money(value) -> str:
    try:
        return f"{float(value):.2f}"
    except Exception:
        return "0.00"


def _fmt_short(value) -> str:
    """Компактная сумма без хвостовых нулей: 20000.00 → 20 000."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = 0.0
    return f"{v:,.2f}".replace(",", " ").replace(".00", "")


def goal_progress_line(goal, month_sum) -> str | None:
    """Прогресс к цели месяца: ██████░░░░ 60% · осталось N₽ (None — цель не задана)."""
    try:
        goal = float(goal)
    except (TypeError, ValueError):
        goal = 0.0
    if goal <= 0:
        return None
    try:
        month_sum = float(month_sum)
    except (TypeError, ValueError):
        month_sum = 0.0
    ratio = max(0.0, min(month_sum / goal, 1.0))
    filled = int(round(ratio * 10))
    bar = "█" * filled + "░" * (10 - filled)
    if month_sum >= goal:
        return f"{bar} 🎉 цель достигнута ({_fmt_short(goal)}₽)"
    remaining = goal - month_sum
    return f"{bar} {int(ratio * 100)}% · осталось {_fmt_short(remaining)}₽"


def cached_balance() -> str | None:
    """Общий баланс из кэша (без сетевого запроса). None, если кэш пуст/устарел."""
    import time as _time

    if _BALANCE_CACHE["at"] and _time.monotonic() - _BALANCE_CACHE["at"] < _BALANCE_CACHE_TTL:
        total = _BALANCE_CACHE.get("total")
        if total and total != "н/д":
            return total
    return None


def _get_balance_info() -> tuple[str, str]:
    total = "н/д"
    available = "н/д"

    try:
        import time as _time

        now = _time.monotonic()
        if _BALANCE_CACHE["at"] and now - _BALANCE_CACHE["at"] < _BALANCE_CACHE_TTL:
            return _BALANCE_CACHE["total"], _BALANCE_CACHE["available"]

        from plbot.playerokbot import get_playerok_bot

        plbot = get_playerok_bot()
        if not plbot or not plbot.is_connected or not plbot.playerok_account:
            return total, available

        acc = plbot.playerok_account.get()
        profile = getattr(acc, "profile", None)
        balance = getattr(profile, "balance", None)
        if not balance:
            return total, available

        total = _money(getattr(balance, "value", 0))
        available = _money(getattr(balance, "available", 0))
        _BALANCE_CACHE.update(total=total, available=available, at=now)
    except Exception:
        pass

    return total, available


_PERIOD_TITLES = {
    "calweek": "За неделю",
    "week": "За 7 дней",
    "month": "За месяц",
    "all": "За всё время",
}


def _fmt_day(key: str) -> str:
    try:
        return datetime.strptime(key, "%Y-%m-%d").strftime("%d.%m.%Y")
    except Exception:
        return key


def top_item_text(top_item: dict | None) -> str:
    """Строка «Самый популярный товар»: только название цитатой —
    без количества и суммы. Используется и в статистике, и в профиле."""
    if not top_item:
        return "🔥 Самый популярный товар: —"
    return (
        "🔥 Самый популярный товар:\n"
        f"<blockquote>{escape(str(top_item['name']))}</blockquote>"
    )


def _journal_lines(summary: dict, period: str, stats) -> str:
    lines = []
    best_day = summary.get("best_day")
    label = "Лучший день месяца" if period == "month" else "Лучший день"
    if best_day:
        lines.append(
            f"🏆 {label}: <b>{_money(best_day['sum'])}</b>₽\n"
            f"<blockquote>{_fmt_day(best_day['date'])}</blockquote>"
        )
    else:
        lines.append(f"🏆 {label}: —")
    lines.append(top_item_text(summary.get("top_item")))

    return "\n".join(lines)


def stats_text(period: str = "all"):
    stats = get_stats()
    if period not in _PERIOD_TITLES:
        period = "all"

    if stats is None:
        return textwrap.dedent(
            """
            📊 <b>Статистика Playerok бота</b>

            ❌ Нет данных о статистике
            """
        )

    launch_time = "Не запущен"
    if stats.bot_launch_time:
        try:
            launch_time = stats.bot_launch_time.strftime("%d.%m.%Y %H:%M:%S")
        except (AttributeError, ValueError):
            launch_time = "Ошибка формата даты"

    month_started = "—"
    try:
        if getattr(stats, "month_started_at", None):
            month_started = stats.month_started_at.strftime("%d.%m.%Y %H:%M:%S")
    except Exception:
        pass

    if period in ("week", "calweek"):
        summary = summarize_days(period_days(period))
        sales_count = summary["sales_count"]
        refund_count = summary["refund_count"]
        reviews_count = summary["reviews_count"]
        sales_sum = summary["sales_sum"]
        refund_sum = summary["refund_sum"]
        raises_sum = summary["raises_sum"]
    elif period == "month":
        # Счётчики месяца — из агрегатов (они велись и до дневного журнала).
        summary = summarize_days(period_days("month"))
        sales_count = getattr(stats, "sales_month_count", 0)
        refund_count = getattr(stats, "refund_month_count", 0)
        reviews_count = getattr(stats, "reviews_month_count", 0)
        sales_sum = getattr(stats, "sales_month_sum", 0.0)
        refund_sum = getattr(stats, "refund_month_sum", 0.0)
        raises_sum = getattr(stats, "raises_month_sum", 0.0)
    else:
        summary = summarize_days(sorted((getattr(stats, "daily", None) or {}).keys()))
        sales_count = getattr(stats, "sales_total_count", 0)
        refund_count = getattr(stats, "refund_total_count", 0)
        reviews_count = getattr(stats, "reviews_total_count", 0)
        sales_sum = getattr(stats, "sales_total_sum", 0.0)
        refund_sum = getattr(stats, "refund_total_sum", 0.0)
        raises_sum = getattr(stats, "raises_total_sum", 0.0)

    # Продажи текущего месяца — для цели (независимо от выбранного периода).
    month_sales_sum = float(getattr(stats, "sales_month_sum", 0.0) or 0.0)

    balance_total, balance_available = _get_balance_info()

    # Результат до комиссий и себестоимости = продажи − возвраты − расходы на поднятия/восстановления.
    # Приближение: без комиссии площадки (процент Playerok зависит от лота).
    profit = sales_sum - refund_sum - raises_sum

    average = f"{_money(sales_sum / sales_count)}₽" if sales_count else "—"
    refund_share = f"{refund_sum / sales_sum:.1%}" if sales_sum > 0 else "—"
    caption = (
        f"📊 <b>Статистика Playerok бота</b>\n"
        f"📅 Первый запуск: {launch_time}\n"
        f"🗓️ Начало месяца: {month_started}\n"
        f"<b>Режим:</b> {_PERIOD_TITLES[period]}\n\n"
        + _journal_lines(summary, period, stats)
        + "\n\n⚠️ <i>Статистика обновляется только во время работы бота.</i>"
    )

    # Цель месяца: прогресс по продажам месяца (значение хранится в config)
    goal_value = 0.0
    try:
        goal_value = float((sett.get("config").get("playerok", {}) or {}).get("month_goal", 0.0) or 0.0)
    except Exception:
        goal_value = 0.0

    blocks = [
        kv_card("👛", "Баланс", [
            ("💰 Всего", f"{balance_total}₽"),
            ("💸 Можно вывести", f"{balance_available}₽"),
        ]),
        kv_card("💼", "Продажи и отзывы", [
            ("📦 Продажи", str(sales_count)),
            ("💳 Средний чек", average),
            ("↩️ Доля возвратов по сумме", refund_share),
            ("🔄 Возвраты", str(refund_count)),
            ("⭐ Отзывы", str(reviews_count)),
        ]),
        kv_card("💵", "Суммы", [
            ("💰 Продажи", f"{_money(sales_sum)}₽"),
            ("↩️ Возвраты", f"{_money(refund_sum)}₽"),
            ("📈 Поднятия/восстановления", f"{_money(raises_sum)}₽"),
        ]),
        kv_card("🎯", "До комиссий и себестоимости", [
            ("💵 Продажи − возвраты − поднятия", f"{_money(profit)}₽"),
        ], header=None, columns=(1.9, 1)),
    ]
    goal_line = goal_progress_line(goal_value, month_sales_sum)
    if goal_line:
        blocks.append(kv_card("🏁", "Цель месяца", [("Прогресс", goal_line)]))

    try:
        img = render_cards(blocks)
        if img:
            return RichText(caption, img)
    except Exception:
        pass

    # Fallback без Pillow: прежний текстовый вид
    txt = (
        f"📊 <b>Статистика Playerok бота</b>\n\n"
        f"<b>👛 Баланс</b>\n<blockquote>💰 Всего: {balance_total}₽\n💸 Можно вывести: {balance_available}₽</blockquote>\n\n"
        f"<b>💼 Продажи</b>\n<blockquote>📦 Всего: {sales_count}\n🔄 Возвраты: {refund_count}\nСредний чек: {average}\nДоля возвратов по сумме: {refund_share}</blockquote>\n\n"
        f"<b>💵 Суммы</b>\n<blockquote>💰 Продажи: {_money(sales_sum)}₽\n↩️ Возвраты: {_money(refund_sum)}₽\n📈 Поднятия: {_money(raises_sum)}₽\n🎯 Итог до комиссий и себестоимости: {_money(profit)}₽</blockquote>"
    )
    return txt


def stats_kb(period: str = "all"):
    def _btn(key: str) -> InlineKeyboardButton:
        mark = "📌" if period == key else "📍"
        return InlineKeyboardButton(
            text=f"{mark} {_PERIOD_TITLES[key]}",
            callback_data=calls.StatsNavigation(to=key).pack(),
        )

    # График строится по дневному журналу; для «всё время» показываем месяц.
    chart_period = period if period in ("week", "calweek", "month") else "month"

    # Цель и вечерняя сводка — состояние прямо на кнопках
    try:
        goal_value = float((sett.get("config").get("playerok", {}) or {}).get("month_goal", 0.0) or 0.0)
    except Exception:
        goal_value = 0.0
    from .menu import _ib
    goal_btn = (
        _ib(f"👑 Цель: {_money(goal_value)}₽ · изменить", "set_month_goal", "👑")
        if goal_value > 0
        else _ib("👑 Задать цель месяца", "set_month_goal", "👑")
    )
    try:
        digest_on = bool(sett.get("config").get("telegram", {}).get("bot", {}).get("evening_digest_enabled", True))
    except Exception:
        digest_on = True
    digest_btn = _ib(
        f"🗓 Сводка 21:00: {'🟢' if digest_on else '🔴'}",
        "toggle_evening_digest", "🗓",
    )

    rows = [
        [_btn("calweek"), _btn("week")],
        [_btn("month"), _btn("all")],
        [_ib("📈 График", calls.StatsChart(period=chart_period, metric="sales_sum").pack(), "📈")],
        [goal_btn],
        [digest_btn],
        [_ib("⬅️ Назад", calls.MenuPagination(page=0).pack(), "⬅️")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def stats_chart_text(period: str = "week", metric: str = "sales_sum") -> str:
    """Экран «📈 График»: текстовый столбчатый график по дневному журналу."""
    if period not in ("week", "calweek", "month"):
        period = "week"
    if metric not in CHART_METRICS:
        metric = "sales_sum"

    title, unit = CHART_METRICS[metric]
    lines = render_daily_chart(period, metric)
    total = chart_period_total(period, metric)
    series = daily_values(period)
    max_value = max((day[metric] for day in series), default=0.0)
    best_day = max(series, key=lambda d: d[metric]) if series and max_value > 0 else None

    unit_suffix = "₽" if unit == "₽" else f" {unit}"
    total_str = f"{total:,.2f}".replace(",", " ").replace(".00", "")

    txt = textwrap.dedent(
        f"""
        📈 <b>{title} по дням</b> — {_PERIOD_TITLES[period]}

        <pre>{escape(chr(10).join(lines))}</pre>

        <b>Всего за период:</b> {total_str}{unit_suffix}
        """
    ).strip("\n")

    if best_day and best_day[metric] > 0:
        best_value = f"{best_day[metric]:,.2f}".replace(",", " ").replace(".00", "")
        txt += f"\n🏆 Лучший день: {_fmt_day(best_day['date'])} — <b>{best_value}{unit_suffix}</b>"
    elif all(day[metric] == 0 for day in series):
        txt += "\n📭 За этот период данных пока нет — график появится по мере работы бота."

    txt += textwrap.dedent(
        """

        ⚠️ Данные берутся из дневного журнала (с момента его ведения).
        """
    )
    return txt


def stats_chart_kb(period: str = "week", metric: str = "sales_sum") -> InlineKeyboardMarkup:
    """Клавиатура графика: переключение метрики и периода, возврат к статистике."""
    if period not in ("week", "calweek", "month"):
        period = "week"
    if metric not in CHART_METRICS:
        metric = "sales_sum"

    metric_labels = {
        "sales_sum": "💰 Выручка",
        "sales_count": "📦 Продажи",
        "refund_count": "↩️ Возвраты",
        "raises_sum": "🚀 Поднятия",
    }

    metric_row = [
        InlineKeyboardButton(
            text=f"{'📌' if metric == key else '📍'} {label}",
            callback_data=calls.StatsChart(period=period, metric=key).pack(),
        )
        for key, label in metric_labels.items()
    ]

    def _period_btn(key: str) -> InlineKeyboardButton:
        mark = "📌" if period == key else "📍"
        return InlineKeyboardButton(
            text=f"{mark} {_PERIOD_TITLES[key]}",
            callback_data=calls.StatsChart(period=key, metric=metric).pack(),
        )

    rows = [
        metric_row[:2],
        metric_row[2:],
        [_period_btn("calweek"), _period_btn("week"), _period_btn("month")],
        [InlineKeyboardButton(
            text="⬅️ К статистике",
            callback_data=calls.StatsNavigation(to=period).pack(),
        )],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)

