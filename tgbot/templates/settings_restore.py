import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


def settings_restore_text():
    config = sett.get("config")
    is_all_mode = bool(config["playerok"]["auto_restore_items"]["all"])
    auto_restore_items_expired = "🟢 Включено" if bool(config["playerok"]["auto_restore_items"].get("expired", False)) else "🔴 Выключено"
    auto_restore_items_all = "Все товары" if is_all_mode else "Указанные товары"
    auto_restore_items = sett.get("auto_restore_items")
    auto_restore_items_included = len(auto_restore_items["included"])
    auto_restore_items_excluded = len(auto_restore_items["excluded"])

    restore_pairs = [
        ("⏰ Истёкшие", auto_restore_items_expired),
        ("📦 Восстанавливать", auto_restore_items_all),
        ("➖ Исключённые" if is_all_mode else "➕ Включённые",
         str(auto_restore_items_excluded) if is_all_mode else str(auto_restore_items_included)),
    ]
    caption = (
        "⚙️ <b>Настройки → ♻️ Восстановление</b>\n\n"
        "ℹ️ Купленный товар бот заново выставляет на продажу сам.\n\n"
        "💡 Настраивать удобнее через «Оставлять в продаже» на сайте Playerok (/items).\n\n"
        "Выберите параметр для изменения ↓"
    )
    try:
        img = render_cards([kv_card("♻️", "Состояние", restore_pairs)])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    # Fallback без Pillow
    return (
        "⚙️ <b>Настройки → ♻️ Восстановление</b>\n\n"
        "<blockquote>" + "\n".join(f"{a}: {b}" for a, b in restore_pairs) + "</blockquote>\n\n"
        "<b>Что такое автоматическое восстановление товаров?</b>\n"
        "На Playerok, как только ваш товар покупают — он исчезает из продажи. Бот может автоматически восстанавливать купленный товар, чтобы он снова был на продаже.\n\n"
        "💡 <b>Совет:</b> авто-восстановление лучше настраивать через параметр «Оставлять в продаже» на сайте Playerok (/items).\n\n"
        "Выберите параметр для изменения ↓"
    )


def settings_restore_kb():
    config = sett.get("config")
    is_all_mode = bool(config["playerok"]["auto_restore_items"]["all"])
    auto_restore_items_expired = "🟢 Включено" if bool(config["playerok"]["auto_restore_items"].get("expired", False)) else "🔴 Выключено"
    auto_restore_items_all = "Все товары" if is_all_mode else "Указанные товары"
    auto_restore_items = sett.get("auto_restore_items")
    auto_restore_items_included = len(auto_restore_items["included"])
    auto_restore_items_excluded = len(auto_restore_items["excluded"])

    rows = [
        [InlineKeyboardButton(text=f"⏰ Истёкшие: {auto_restore_items_expired}", callback_data="switch_auto_restore_items_expired")],
        [InlineKeyboardButton(text=f"📦 Восстанавливать: {auto_restore_items_all}", callback_data="switch_auto_restore_items_all")],
    ]

    if is_all_mode:
        rows.append([
            InlineKeyboardButton(
                text=f"➖ Исключенные: {auto_restore_items_excluded}",
                callback_data=calls.ExcludedRestoreItemsPagination(page=0).pack(),
            )
        ])
    else:
        rows.append([
            InlineKeyboardButton(
                text=f"➕ Включенные: {auto_restore_items_included}",
                callback_data=calls.IncludedRestoreItemsPagination(page=0).pack(),
            )
        ])

    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuPagination(page=0).pack())])

    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def settings_restore_float_text(placeholder: str):
    txt = textwrap.dedent(f"""
        ⚙️ <b>Настройки → ♻️ Восстановление</b>
        \n{placeholder}
    """)
    return txt
