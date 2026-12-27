import math
import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from core.plugins import get_visible_plugins

from .. import callback_datas as calls


def plugins_text():
    plugins = get_visible_plugins()
    txt = (
        f"🔌 <b>Плагины</b>\n"
        f"Установлено: <b>{len(plugins)}</b>\n\n"
        "Нажмите на название плагина, чтобы открыть его управление. "
        "Для добавления нового используйте кнопку ниже.\n\n"
        "💡 <i>После установки или удаления плагина — /restart.</i>\n\n"
        "Выберите плагин ↓"
    )
    return txt


def plugins_kb(page: int = 0):
    plugins = get_visible_plugins()
    rows = []
    items_per_page = 7
    total_pages = math.ceil(len(plugins) / items_per_page)
    total_pages = total_pages if total_pages > 0 else 1

    if page < 0: page = 0
    elif page >= total_pages: page = total_pages - 1

    start_offset = page * items_per_page
    end_offset = start_offset + items_per_page

    for plugin in list(plugins)[start_offset:end_offset]:
        rows.append([InlineKeyboardButton(text=plugin.meta.name, callback_data=calls.PluginPage(uuid=plugin.uuid).pack())])

    if total_pages > 1:
        buttons_row = []
        btn_back = InlineKeyboardButton(text="←", callback_data=calls.PluginsPagination(page=page - 1).pack()) if page > 0 else InlineKeyboardButton(text="🛑", callback_data="123")
        buttons_row.append(btn_back)

        btn_pages = InlineKeyboardButton(text=f"{page+1}/{total_pages}", callback_data="enter_plugin_page")
        buttons_row.append(btn_pages)

        btn_next = InlineKeyboardButton(text="→", callback_data=calls.PluginsPagination(page=page+1).pack()) if page < total_pages - 1 else InlineKeyboardButton(text="🛑", callback_data="123")
        buttons_row.append(btn_next)
        rows.append(buttons_row)

    rows.append([InlineKeyboardButton(text="➕ Добавить плагин", callback_data="plugin_add_warning")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuPagination(page=0).pack())])

    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb
