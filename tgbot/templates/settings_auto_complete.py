import textwrap

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


def settings_auto_complete_text():
    config = sett.get("config")
    auto_complete_config = config["playerok"]["auto_complete_deals"]
    auto_complete_items = sett.get("auto_complete_items")

    confirm_all = bool(auto_complete_config.get("all", True))
    confirm_mode = "Все лоты" if confirm_all else "Только включённые"
    included_count = len((auto_complete_items or {}).get("included", []))
    excluded_count = len((auto_complete_items or {}).get("excluded", []))

    if confirm_all:
        mode_instruction = (
            "<b>Как работает режим «Все лоты»?</b>\n"
            "Бот автоматически подтверждает каждую оплаченную сделку, "
            "кроме лотов из списка исключённых."
        )
    else:
        mode_instruction = (
            "<b>Как работает режим «Только включённые»?</b>\n"
            "Бот подтверждает только те сделки, где название товара совпадает "
            "с ключевыми фразами из включённых, и не совпадает с исключёнными."
        )

    complete_pairs = [
        ("📦 Подтверждать", confirm_mode),
        ("➖ Исключённые" if confirm_all else "➕ Включённые",
         str(excluded_count) if confirm_all else str(included_count)),
    ]
    caption = (
        "⚙️ <b>Настройки → ✅ Авто-подтверждение</b>\n\n"
        "<b>Что такое авто-подтверждение?</b>\n"
        "Бот может автоматически переводить оплаченные сделки в статус «выполнено».\n\n"
        f"{mode_instruction}\n\n"
        "Выберите параметр для изменения ↓"
    )
    try:
        img = render_cards([kv_card("✅", "Состояние", complete_pairs)])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    return (
        "⚙️ <b>Настройки → ✅ Авто-подтверждение</b>\n\n"
        "<blockquote>" + "\n".join(f"{a}: {b}" for a, b in complete_pairs) + "</blockquote>\n\n"
        "<b>Что такое Авто-подтверждение?</b>\n"
        "Бот может автоматически переводить оплаченные сделки в статус «выполнено».\n\n"
        f"{mode_instruction}\n\n"
        "Выберите параметр для изменения ↓"
    )


def settings_auto_complete_kb():
    config = sett.get("config")
    auto_complete_config = config["playerok"]["auto_complete_deals"]
    auto_complete_items = sett.get("auto_complete_items")

    confirm_all = bool(auto_complete_config.get("all", True))
    confirm_mode = "Все лоты" if confirm_all else "Только включённые"
    included_count = len((auto_complete_items or {}).get("included", []))
    excluded_count = len((auto_complete_items or {}).get("excluded", []))

    rows = [[InlineKeyboardButton(text=f"📦 Подтверждать: {confirm_mode}", callback_data="switch_auto_complete_deals_all")]]

    if confirm_all:
        rows.append([
            InlineKeyboardButton(
                text=f"➖ Исключённые: {excluded_count}",
                callback_data=calls.ExcludedAutoCompleteItemsPagination(page=0).pack(),
            )
        ])
    else:
        rows.append([
            InlineKeyboardButton(
                text=f"➕ Включённые: {included_count}",
                callback_data=calls.IncludedAutoCompleteItemsPagination(page=0).pack(),
            )
        ])

    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuPagination(page=0).pack())])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def settings_auto_complete_float_text(placeholder: str):
    txt = textwrap.dedent(
        f"""
        ⚙️ <b>Настройки → ✅ Авто-подтверждение</b>
        \n{placeholder}
    """
    )
    return txt
