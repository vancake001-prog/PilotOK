import re
import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

from __init__ import BOT_NAME, VERSION
from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card
from .premium_emoji import button_id, pe
from core import license as lic

SUPPORT_URL = "https://t.me/back1ln"

START_SHORTCUT_MAIN_MENU = "🏠 Главное меню"
START_SHORTCUT_DEALS = "💼 Сделки"
START_SHORTCUT_ITEMS = "📦 Товары"
START_SHORTCUT_CHATS = "💬 Чаты"
START_SHORTCUT_PROFILE = "👤 Профиль"
START_SHORTCUT_REVIEWS = "⭐ Отзывы"
START_SHORTCUT_WALLET = "👛 Кошелёк"


def _menu_is_newbie() -> bool:
    """Новичок — аккаунт PlayerOK ещё не подключён."""
    try:
        cfg = sett.get("config") or {}
        return not str((cfg.get("playerok", {}).get("api", {}).get("token") or "")).strip()
    except Exception:
        return False


def _menu_status_pairs() -> list[tuple]:
    """Пары «параметр — значение» для статус-таблицы главного меню
    (только локальные данные, без сетевых запросов)."""
    rows: list[tuple] = [("⚙️ Версия", f"v{VERSION}")]

    try:
        from core.error_stats import get_playerok_connection_health

        health = get_playerok_connection_health()
        level = int(health.get("level") or 0)
        if level >= 4:
            icon, label = "🟢", "стабильно"
        elif level >= 2:
            icon, label = "🟡", "нестабильно"
        else:
            icon, label = "🔴", "проблемы"
        errors_10m = int(health.get("errors_10m") or 0)
        detail = label if not errors_10m else f"{label}, ошибок: {errors_10m}"
        rows.append(("🌐 PlayerOK", "Не подключён" if _menu_is_newbie() else f"{icon} {detail}"))
    except Exception:
        pass

    try:
        from tgbot.telegrambot import get_telegram_bot

        if get_telegram_bot() is not None:
            rows.append(("✈️ Telegram", "🟢 на связи"))
        else:
            rows.append(("✈️ Telegram", "🔴 не запущен"))
    except Exception:
        pass

    try:
        from plbot.stats import get_stats

        st = get_stats()
        rows.append(("💼 Сделки за месяц", str(int(st.sales_month_count))))
        money = f"{float(st.sales_month_sum):,.2f}".replace(",", " ").replace(".00", "")
        rows.append(("💰 Выручка за месяц", f"{money} ₽"))
        if st.sales_month_count:
            average = f"{st.sales_month_sum / st.sales_month_count:,.2f}".replace(",", " ")
            rows.append(("💳 Средний чек", f"{average} ₽"))
        goal = float((sett.get("config") or {}).get("playerok", {}).get("month_goal") or 0)
        if goal > 0:
            rows.append(("🎯 Цель месяца", f"{st.sales_month_sum / goal:.1%}"))
    except Exception:
        pass

    # Баланс показываем только из кэша (без сетевого запроса к Playerok):
    # свежее значение появляется после открытия «📊 Статистика».
    try:
        from .stats import cached_balance

        total = cached_balance()
        if total:
            rows.append(("👛 Баланс", f"{total}₽"))
    except Exception:
        pass

    return rows


def menu_text():
    """Главное меню: шапка + статус-таблица-карточка (как в референсе)."""
    hint = "💡 Начни с «Быстрый старт» ↓" if _menu_is_newbie() else "Выберите раздел ниже ↓"
    caption = f"{pe('🏠')} <b>{BOT_NAME}</b> — главное меню\n\n{hint}"
    try:
        rows = _menu_status_pairs()
        if rows:
            split = next((i for i, (label, _) in enumerate(rows) if label.startswith("💼")), len(rows))
            blocks = [kv_card("⚙️", "Подключения и версия", rows[:split], header=None, columns=(1, 1))]
            if rows[split:]:
                blocks.append(kv_card("📊", "Обзор продаж", rows[split:], header=None, columns=(1, 1)))
            img = render_cards(blocks)
            if img:
                return RichText(caption, str(img))
    except Exception:
        pass
    # Fallback без Pillow: старый вид blockquote
    rows = _menu_status_pairs()
    status_block = "<blockquote>" + "\n".join(f"{a}: {b}" for a, b in rows) + "</blockquote>"
    hint = "💡 Начни с «Быстрый старт» ↓" if _menu_is_newbie() else "Выберите раздел ниже ↓"
    return f"🏠 <b>PilotOK</b> — главное меню\n\n{status_block}\n\n{hint}"


def start_banner_caption_text() -> str:
    txt = textwrap.dedent("""
        👋 <b>Привет!</b>

        <b>PilotOK</b> — автопилот продаж на Playerok: отвечает покупателям,
        выдаёт товар и поднимает объявления, пока ты занимаешься своим.

        Кнопки снизу — всё под рукой 👇
    """)
    return txt.strip()


def start_shortcuts_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=START_SHORTCUT_MAIN_MENU),
            ],
            [
                KeyboardButton(text=START_SHORTCUT_DEALS),
                KeyboardButton(text=START_SHORTCUT_ITEMS),
            ],
            [
                KeyboardButton(text=START_SHORTCUT_CHATS),
                KeyboardButton(text=START_SHORTCUT_PROFILE),
            ],
            [
                KeyboardButton(text=START_SHORTCUT_REVIEWS),
                KeyboardButton(text=START_SHORTCUT_WALLET),
            ],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder="Выберите раздел",
    )


def _cfg_enabled(path: list, default=False) -> bool | None:
    """Читает булев переключатель из config.json по пути ключей (без исключений)."""
    try:
        obj = sett.get("config") or {}
        for key in path:
            if not isinstance(obj, dict):
                return default
            obj = obj.get(key)
        if obj is None:
            return None
        return bool(obj)
    except Exception:
        return None


_LEAD_EMOJI_RE = re.compile(
    r"^["
    r"\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u23FF\u24C2"
    r"\u25A0-\u25FF\u2600-\u27BF\u2B00-\u2BFF\u2900-\u297F"
    r"\u3030\u303D\u3297\u3299\uFE0F\u200D\u20E3\u00A9\u00AE\u2122"
    r"]+\s*"
)


def _urlb(text: str, icon: str | None = None):
    """Кнопка-ссылка (поддержка) с премиум-иконкой."""
    kwargs = {"text": text, "url": SUPPORT_URL}
    bid = button_id(icon) if icon else None
    if bid:
        kwargs["text"] = _LEAD_EMOJI_RE.sub("", text, count=1)
        kwargs["icon_custom_emoji_id"] = bid
    return InlineKeyboardButton(**kwargs)


def _ib(text: str, callback: str, icon: str | None = None):
    """Кнопка с иконкой-стикером из премиум-паков.

    Иконка — ТОЛЬКО премиум-стикер (icon_custom_emoji_id). Когда он есть,
    обычный эмодзи из начала текста убирается: на кнопке одна иконка, без дублей.
    Иконки нет в пака → обычная кнопка с эмодзи в тексте (фоллбэк)."""
    kwargs = {"text": text, "callback_data": callback}
    bid = button_id(icon) if icon else None
    if bid:
        kwargs["text"] = _LEAD_EMOJI_RE.sub("", text, count=1)
        kwargs["icon_custom_emoji_id"] = bid
    return InlineKeyboardButton(**kwargs)


def _st(path: list) -> str:
    """Суффикс состояния для кнопки: 🟢 / 🔴 / пусто, если неизвестно."""
    value = _cfg_enabled(path)
    return "" if value is None else (" 🟢" if value else " 🔴")


def menu_kb(page: int = 0):
    """
    Главное меню: один экран, всё под рукой.
    Сверху — широкая главная кнопка, дальше сетка 2 колонки,
    внизу — широкие кнопки второстепенных разделов.
    Переключатели показывают состояние (🟢/🔴), кнопки — кастомные иконки.
    Параметр page оставлен для совместимости старых вызовов (игнорируется).
    """
    # Без подписки помечаем премиум-разделы 💎 (если подписка вообще включена)
    gem = " 💎" if (getattr(sett, "PREMIUM_ENABLED", False) and not lic.is_active()) else ""

    rows = [
        # Главная кнопка — во всю ширину
        [_ib("Сделки", calls.QuickSection(section="deals").pack(), "💵")],

        # Основная сетка — 2 колонки
        [
            _ib("Чаты", calls.QuickSection(section="chats").pack(), "💬"),
            _ib("Товары", calls.QuickSection(section="items").pack(), "🛍"),
        ],
        [
            _ib("Аккаунт", calls.SettingsNavigation(to="account").pack(), "🥸"),
            _ib("Статистика", calls.StatsNavigation(to="main").pack(), "📊"),
        ],

        # Два раздела-хаба: остальное внутри, меню влезает на любом экране
        [
            _ib(f"Автоматизации{gem}", calls.AutomationHub(page=0).pack(), "🤖"),
            _ib("Настройки", calls.SettingsHub(page=0).pack(), "⚙️"),
        ],
    ]

    if _menu_is_newbie():
        # Новичку: настройка первой строкой; Стоп-все не нужен — нечего глушить
        rows.insert(0, [_ib("Быстрый старт", "quickstart", "🚩")])
    else:
        rows.append([
            _ib("Быстрый старт", "quickstart", "🚩"),
            _ib("Стоп-все", "panic_confirm", "⛔"),
        ])
    rows.append([
        _ib("🧩 Плагины", "desk:plugins", "🧩"),
        _ib("🍎 App Store", "appstore:home", "🍎"),
    ])
    rows.append([_urlb("🆘 Поддержка", "🚨")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def automations_text():
    """🤖 Автоматизации: все автопилоты в одном экране."""
    return f"{pe('🤖')} <b>Автоматизации</b>\n\nЧто бот делает сам — включай и настраивай ↓"


def automations_kb():
    gem = " 💎" if (getattr(sett, "PREMIUM_ENABLED", False) and not lic.is_active()) else ""
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            _ib(f"Авто-выдача{gem}{_st(['playerok', 'auto_deliveries', 'enabled'])}", calls.AutoDeliveriesPagination(page=0).pack(), "🔜"),
            _ib(f"Восстановление{gem}{_st(['playerok', 'auto_restore_items', 'enabled'])}", calls.SettingsNavigation(to="restore").pack(), "🔄"),
        ],
        [
            _ib(f"Авто-поднятие{gem}{_st(['playerok', 'auto_raise_items', 'enabled'])}", calls.SettingsNavigation(to="raise").pack(), "📈"),
            _ib(f"Авто-подтверждение{gem}{_st(['playerok', 'auto_complete_deals', 'enabled'])}", calls.SettingsNavigation(to="auto_complete").pack(), "✔️"),
        ],
        [
            _ib(f"Автоответ{gem}", calls.MessagesNavigation(to="main").pack(), "🗣️"),
            _ib(f"Авто-напоминание{gem}{_st(['playerok', 'auto_reminder', 'enabled'])}", calls.SettingsNavigation(to="auto_reminder").pack(), "⌛"),
        ],
        [_ib("📣 Рассылка", "broadcast_menu", "📣")],
        [_ib("В меню", calls.MenuPagination(page=0).pack(), "🏠")],
    ])


def settings_hub_text():
    """⚙️ Настройки: служебные разделы бота."""
    return f"{pe('⚙️')} <b>Настройки</b>\n\nТонкая настройка бота ↓"


def settings_hub_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            _ib("Уведомления", calls.SettingsNavigation(to="notifications").pack(), "🔔"),
            _ib("Заготовки", calls.SettingsNavigation(to="quick_replies").pack(), "✏️"),
        ],
        [
            _ib("Команды", calls.CustomCommandsPagination(page=0).pack(), "🔖"),
            _ib("Переключатели", calls.SettingsNavigation(to="global_switches").pack(), "⚙️"),
        ],
        [
            _ib("Плагины", calls.PluginsPagination(page=0).pack(), "⚡"),
            _ib("Пользователи", calls.SettingsNavigation(to="users").pack(), "👀"),
        ],
        [_ib("Логи", calls.LogsNavigation(to="main").pack(), "🖥")],
        [_ib("В меню", calls.MenuPagination(page=0).pack(), "🏠")],
    ])


def quickstart_text(config: dict | None = None):
    """🧭 Быстрый старт: чек-лист настройки с живыми галочками (без сети)."""
    try:
        cfg = config if config is not None else sett.get("config")
        playerok = (cfg or {}).get("playerok", {})
        connected = bool((playerok.get("api", {}).get("token") or "").strip())
        tg = playerok.get("tg_logging", {})
        notif = bool(tg.get("enabled") and (tg.get("chat_id") or "").strip())
        pairs = [
            ("🔑 Аккаунт PlayerOK", "✅ подключён" if connected else "⬜ не подключён"),
            ("🚀 Авто-выдача", "✅ включена" if playerok.get("auto_deliveries", {}).get("enabled") else "⬜ выключена"),
            ("📈 Авто-поднятие", "✅ включено" if playerok.get("auto_raise_items", {}).get("enabled") else "⬜ выключено"),
            ("🔔 Уведомления", "✅ включены" if notif else "⬜ выключены"),
        ]
        caption = ("🧭 <b>Быстрый старт</b>\n\n"
                   "Настрой по чек-листу — дальше бот продаёт сам.\n\n"
                   "💡 Начни с <b>авто-выдачи</b>: она отправляет товар покупателю за тебя.")
        img = render_cards([kv_card("🧭", "Чек-лист", pairs, header=None)])
        return RichText(caption, img)
    except Exception:
        return RichText("🧭 <b>Быстрый старт</b>\n\nНастрой бота по чек-листу ниже ↓")


def quickstart_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            _ib("Подключить аккаунт", calls.SettingsNavigation(to="account").pack(), "🔒"),
            _ib("Авто-выдача", calls.AutoDeliveriesPagination(page=0).pack(), "🔜"),
        ],
        [
            _ib("Авто-поднятие", calls.SettingsNavigation(to="raise").pack(), "📈"),
            _ib("Уведомления", calls.SettingsNavigation(to="notifications").pack(), "🔔"),
        ],
        [
            _urlb("Поддержка", "🚨"),
            _ib("В меню", calls.MenuPagination(page=0).pack(), "🏠"),
        ],
    ])


def panic_confirm_text(config: dict | None = None):
    """🛑 Стоп-все: что сейчас работает и будет выключено."""
    try:
        cfg = config if config is not None else sett.get("config")
        playerok = (cfg or {}).get("playerok", {})
        names = []
        for key, title in (
            ("auto_deliveries", "🚀 Авто-выдача"),
            ("auto_restore_items", "♻️ Восстановление"),
            ("auto_raise_items", "📈 Авто-поднятие"),
            ("auto_complete_deals", "✅ Авто-подтверждение"),
            ("auto_reminder", "⏰ Авто-напоминание"),
        ):
            if playerok.get(key, {}).get("enabled"):
                names.append(title)
        if playerok.get("auto_response_enabled"):
            names.append("🤖 Автоответ")
        if names:
            listing = "\n".join(f"• {n}" for n in names)
            return RichText(f"🛑 <b>Стоп-все</b>\n\nСейчас работают:\n{listing}\n\nВыключить их все одним нажатием?")
    except Exception:
        pass
    return RichText("🛑 <b>Стоп-все</b>\n\nВсе автоматизации уже выключены 🟢\nБот ничего не делает сам, пока ты не включишь их в меню.")


def panic_confirm_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib("Да, выключить всё", "panic_stop_all_yes", "⛔")],
        [_ib("Отмена", calls.MenuPagination(page=0).pack(), "🔄")],
    ])


def panic_done_text(turned_off: list | None = None):
    names = turned_off or []
    if not names:
        return RichText("🛑 <b>Стоп-все</b>\n\nВсе автоматизации уже были выключены 🟢")
    listing = "\n".join(f"• {n}" for n in names)
    return RichText(
        f"🛑 <b>Готово — выключено {len(names)}</b>\n\n{listing}\n\n"
        "Теперь бот ничего не делает сам.\nВключить обратно — кнопки в главном меню."
    )


def panic_done_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib("В меню", calls.MenuPagination(page=0).pack(), "🏠")],
    ])
