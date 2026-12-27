import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls


def settings_text():
    config = sett.get("config")
    token_raw = str(config["playerok"]["api"].get("token") or "")
    token = token_raw[:5] + ("*" * 10) if token_raw else "❌ Не задано"
    cookies_status = "Привязаны" if str(config["playerok"]["api"].get("cookies") or "").strip() else "❌ Не заданы"
    user_agent = config["playerok"]["api"]["user_agent"] or "❌ Не задано"
    txt = textwrap.dedent(f"""
        ⚙️ <b>Настройки</b>

        <b>Основные настройки:</b>
        ┣ Cookies: <b>{cookies_status}</b>
        ┣ Токен: <b>{token}</b>
        ┗ User-Agent: <b>{user_agent}</b>

        Перемещайтесь по разделам ниже, чтобы изменить значения параметров ↓
    """)
    return txt


def settings_kb():
    from .menu import _ib
    rows = [
        [_ib("🔒 Авторизация", calls.SettingsNavigation(to="auth").pack(), "🔒")],
        [_ib("🛡 Соединение", calls.SettingsNavigation(to="conn").pack(), "🛡")],
        [_ib("✉️ Подключение к Telegram", calls.SettingsNavigation(to="tgconn").pack(), "✉️")],
        [_ib("🔄 Восстановление", calls.SettingsNavigation(to="restore").pack(), "🔄")],
        [_ib("🔖 Команды", calls.CustomCommandsPagination(page=0).pack(), "🔖")],
        [_ib("🔜 Авто-выдача", calls.AutoDeliveriesPagination(page=0).pack(), "🔜")],
        [_ib("🔔 Настройки Уведомлений", calls.SettingsNavigation(to="notifications").pack(), "🔔")],
        [_ib("🎨 Стиль эмодзи", "desk:emoji_style", "🎨")],
        [_ib("👥 Пользователи", calls.SettingsNavigation(to="users").pack(), "👀")],
        [
        _ib("⬅️ Назад", calls.MenuPagination(page=0).pack(), "⬅️"),
        _ib("🔄️ Обновить", calls.SettingsNavigation(to="default").pack(), "🔄")
        ]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb
