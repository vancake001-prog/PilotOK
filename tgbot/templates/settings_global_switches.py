import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


def settings_global_switches_text():
    config = sett.get("config")
    messages = sett.get("messages")

    enabled_messages = len([m for m in messages.values() if m.get("enabled", False)])
    auto_response_state = f"💚 Включено ({enabled_messages} шт.)" if enabled_messages else "💔 Не настроено"
    sw = lambda key: "💚 Включено" if config["playerok"][key]["enabled"] else "💔 Выключено"

    pairs = [
        ("🤖 Автоответ", auto_response_state),
        ("🔔 Уведомления в Telegram", "💚 Включено" if config["playerok"]["tg_logging"]["enabled"] else "💔 Выключено"),
        ("♻️ Автовыставление товаров", sw("auto_restore_items")),
        ("📈 Автоподнятие товаров", sw("auto_raise_items")),
        ("🚀 Автовыдача товаров", sw("auto_deliveries")),
        ("👀 Чтение чата перед отправкой", sw("read_chat")),
        ("✅ Авто-подтверждение заказов", sw("auto_complete_deals")),
        ("⌨️ Пользовательские команды", "💚 Включено" if config["playerok"]["custom_commands"]["enabled"] else "💔 Выключено"),
    ]
    caption = (
        "⚙️ <b>Настройки → 🎛 Глобальные переключатели</b>\n\n"
        "Быстрое включение/выключение основных функций бота.\n\n"
        "Выберите переключатель ↓"
    )
    try:
        img = render_cards([kv_card("🎛", "Состояние функций", pairs)])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    return (
        "⚙️ <b>Настройки → 🎛 Глобальные Переключатели</b>\n\n"
        "Здесь вы можете быстро включить или выключить основные функции бота.\n\n"
        "<blockquote>" + "\n".join(f"{a}: {b}" for a, b in pairs) + "</blockquote>\n\n"
        "Выберите переключатель ↓"
    )


def settings_global_switches_kb():
    config = sett.get("config")

    auto_response_global = "💚" if config["playerok"].get("auto_response_enabled", True) else "💔"
    tg_logging_enabled = "💚" if config["playerok"]["tg_logging"]["enabled"] else "💔"
    auto_restore_items_enabled = "💚" if config["playerok"]["auto_restore_items"]["enabled"] else "💔"
    auto_raise_items_enabled = "💚" if config["playerok"]["auto_raise_items"]["enabled"] else "💔"
    auto_deliveries_enabled = "💚" if config["playerok"]["auto_deliveries"]["enabled"] else "💔"
    read_chat_enabled = "💚" if config["playerok"]["read_chat"]["enabled"] else "💔"
    auto_complete_deals_enabled = "💚" if config["playerok"]["auto_complete_deals"]["enabled"] else "💔"
    custom_commands_enabled = "💚" if config["playerok"]["custom_commands"]["enabled"] else "💔"

    rows = [
        [InlineKeyboardButton(text=f"{auto_response_global} Автоответ", callback_data="switch_auto_response_enabled")],
        [InlineKeyboardButton(text=f"{tg_logging_enabled} Уведомления в Telegram", callback_data="switch_tg_logging_enabled")],
        [InlineKeyboardButton(text=f"{auto_restore_items_enabled} Автовыставление товаров", callback_data="switch_auto_restore_items_enabled")],
        [InlineKeyboardButton(text=f"{auto_raise_items_enabled} Автоподнятие товаров", callback_data="switch_auto_raise_items_enabled")],
        [InlineKeyboardButton(text=f"{auto_deliveries_enabled} Автовыдача товаров", callback_data="switch_auto_deliveries_enabled")],
        [InlineKeyboardButton(text=f"{read_chat_enabled} Чтение чата перед отправкой", callback_data="switch_read_chat_enabled")],
        [InlineKeyboardButton(text=f"{auto_complete_deals_enabled} Авто-подтверждение заказов", callback_data="switch_auto_complete_deals_enabled")],
        [InlineKeyboardButton(text=f"{custom_commands_enabled} Пользовательские команды", callback_data="switch_custom_commands_enabled")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuPagination(page=0).pack())]
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def settings_global_switches_float_text(placeholder: str):
    txt = textwrap.dedent(f"""
        ⚙️ <b>Настройки → 🎛 Глобальные Переключатели</b>
        \n{placeholder}
    """)
    return txt
