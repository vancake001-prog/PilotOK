import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card
def _cut(v, n=42):
    v = str(v)
    return v if len(v) <= n else v[:n - 1] + "…"



def settings_conn_text():
    config = sett.get("config")
    proxy = config["playerok"]["api"]["proxy"] or "❌ Не задано"
    requests_timeout = config["playerok"]["api"]["requests_timeout"] or "❌ Не задано"
    listener_requests_delay = config["playerok"]["api"]["listener_requests_delay"] or "❌ Не задано"

    caption = (
        "⚙️ <b>Настройки → 📶 Соединение</b>\n\n"
        "ℹ️ <i>Таймаут</i> — сколько ждать ответ от Playerok. "
        "<i>Периодичность</i> — как часто бот опрашивает сайт: ниже 4 сек ставить не стоит, Playerok может забанить IP.\n\n"
        "Выберите параметр для изменения ↓"
    )
    try:
        img = render_cards([kv_card("📶", "Параметры соединения", [
            ("🌍 Прокси", _cut(proxy)),
            ("🛜 Таймаут", f"{requests_timeout}"),
            ("⏱ Периодичность запросов", f"{listener_requests_delay}"),
        ])])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    return (
        "⚙️ <b>Настройки → 📶 Соединение</b>\n\n"
        f"🌍 <b>Прокси:</b> {proxy}\n"
        f"🛜 <b>Таймаут:</b> {requests_timeout}\n"
        f"⏱️ <b>Периодичность запросов:</b> {listener_requests_delay}\n\n"
        "ℹ️ <i>Таймаут</i> — сколько ждать ответ от Playerok. "
        "<i>Периодичность</i> — как часто бот опрашивает сайт: ниже 4 сек не ставьте, Playerok может забанить IP.\n\n"
        "Выберите параметр для изменения ↓"
    )


def settings_conn_kb():
    config = sett.get("config")
    proxy = config["playerok"]["api"]["proxy"] or "❌ Не задано"
    requests_timeout = config["playerok"]["api"]["requests_timeout"] or "❌ Не задано"
    listener_requests_delay = config["playerok"]["api"]["listener_requests_delay"] or "❌ Не задано"
    rows = [
        [InlineKeyboardButton(text=f"🌐 Прокси: {proxy}", callback_data="enter_proxy")],
        [InlineKeyboardButton(text=f"🛜 Таймаут подключения к playerok.com: {requests_timeout}", callback_data="enter_requests_timeout")],
        [InlineKeyboardButton(text=f"⏱️ Периодичность запросов к playerok.com: {listener_requests_delay}", callback_data="enter_listener_requests_delay")],
        [
        InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.SettingsNavigation(to="default").pack()),
        InlineKeyboardButton(text="🔄️ Обновить", callback_data=calls.SettingsNavigation(to="conn").pack())
        ]
    ]
    if config["playerok"]["api"]["proxy"]: rows[0].append(InlineKeyboardButton(text=f"❌🌐 Убрать прокси", callback_data="clean_proxy"))
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def settings_conn_float_text(placeholder: str):
    txt = textwrap.dedent(f"""
        ⚙️ <b>Настройки → 📶 Соединение</b>
        \n{placeholder}
    """)
    return txt