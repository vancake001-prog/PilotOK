import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett
from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card
def _cut(v, n=42):
    v = str(v)
    return v if len(v) <= n else v[:n - 1] + "…"



def account_text():
    config = sett.get("config")

    # Токен с маскировкой
    token = str(config["playerok"]["api"].get("token") or "")
    token_display = f"{token[:5]}{'*' * (len(token) - 5) if len(token) > 5 else ''}" if token else "❌ Не задан"
    cookies_status = "Привязаны" if str(config["playerok"]["api"].get("cookies") or "").strip() else "❌ Не заданы"

    user_agent = config["playerok"]["api"]["user_agent"] or "❌ Не задан"
    proxy = config["playerok"]["api"].get("proxy") or "❌ Не задан"
    timeout = config["playerok"]["api"].get("requests_timeout", 30)

    caption = "👤 <b>Управление аккаунтом</b>\n\nВыберите параметр для изменения ↓"
    try:
        img = render_cards([kv_card("⚙️", "Текущие настройки", [
            ("🍪 Cookies", cookies_status),
            ("🔐 Токен", token_display or "❌ Не задан"),
            ("🎩 User-Agent", _cut(user_agent)),
            ("🌍 Прокси", _cut(proxy)),
            ("⏱ Таймаут запросов", f"{timeout} сек"),
        ])])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    return (
        "👤 <b>Управление аккаунтом</b>\n\n"
        "<blockquote>Cookies: " + cookies_status
        + "\nТокен: " + (token_display or "❌ Не задан")
        + "\nUser-Agent: " + str(user_agent)
        + "\nПрокси: " + str(proxy)
        + f"\nТаймаут запросов: {timeout} сек</blockquote>\n\n"
        "Выберите параметр для изменения ↓"
    )


def account_kb():
    rows = [
        [
            InlineKeyboardButton(
                text="🍪 Изменить cookies",
                callback_data=calls.AccountAction(action="change_token").pack()
            )
        ],
        [
            InlineKeyboardButton(
                text="🔄 Изменить User-Agent",
                callback_data=calls.AccountAction(action="change_user_agent").pack()
            )
        ],
        [
            InlineKeyboardButton(
                text="🔌 Настроить прокси",
                callback_data=calls.AccountAction(action="setup_proxy").pack()
            )
        ],
        [
            InlineKeyboardButton(
                text="⏱ Изменить таймаут",
                callback_data=calls.AccountAction(action="change_timeout").pack()
            )
        ],
        [
            InlineKeyboardButton(
                text="📊 Информация о профиле",
                callback_data=calls.AccountAction(action="profile_info").pack()
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data=calls.MenuNavigation(to="main").pack()
            ),
            InlineKeyboardButton(
                text="🔄 Обновить",
                callback_data=calls.MenuNavigation(to="account").pack()
            )
        ]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb
