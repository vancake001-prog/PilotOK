import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


def settings_notifications_text():
    config = sett.get("config")
    tg_logging_chat_id = config["playerok"]["tg_logging"]["chat_id"] or "✔️ Ваш чат с ботом"
    ev = config["playerok"]["tg_logging"]["events"] or {}
    e = lambda key, default=True: "🔔 Вкл" if ev.get(key, default) else "🔕 Выкл"

    pairs = [
        ("💬 Чат для уведомлений", str(tg_logging_chat_id)),
        ("📩 Новое сообщение от пользователя", e("new_user_message")),
        ("🖥 Новое системное сообщение", e("new_system_message")),
        ("⌨️ Получена команда", e("command_received")),
        ("💼 Новая сделка", e("new_deal")),
        ("🚀 Выдача товара", e("auto_delivery")),
        ("📈 Товар поднят", e("item_raised", False)),
        ("⭐ Новый отзыв", e("new_review")),
        ("⚠️ Жалоба в сделке", e("new_problem")),
        ("🔄 Статус сделки изменился", e("deal_status_changed")),
    ]
    caption = (
        "⚙️ <b>Настройки → 🔔 Уведомления</b>\n\n"
        "Выберите событие, чтобы включить или выключить уведомление о нём ↓"
    )
    try:
        img = render_cards([kv_card("🔔", "Типы уведомлений", pairs)])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    return (
        "⚙️ <b>Настройки → 🔔 Уведомления</b>\n\n"
        f"💬 <b>ID чата:</b> <b>{tg_logging_chat_id}</b>\n\n"
        "<blockquote>" + "\n".join(f"{a}: {b}" for a, b in pairs[1:]) + "</blockquote>\n\n"
        "Выберите параметр для изменения ↓"
    )


def settings_notifications_kb():
    config = sett.get("config")
    # tg_logging_chat_id = config["playerok"]["tg_logging"]["chat_id"] or "✔️ Ваш чат с ботом"
    tg_logging_events = config["playerok"]["tg_logging"]["events"] or {}
    event_new_user_message = "🔔" if tg_logging_events.get("new_user_message", True) else "🔕"
    event_new_system_message = "🔔" if tg_logging_events.get("new_system_message", True) else "🔕"
    event_command_received = "🔔" if tg_logging_events.get("command_received", True) else "🔕"
    event_new_deal = "🔔" if tg_logging_events.get("new_deal", True) else "🔕"
    event_auto_delivery = "🔔" if tg_logging_events.get("auto_delivery", True) else "🔕"
    event_item_raised = "🔔" if tg_logging_events.get("item_raised", False) else "🔕"
    event_new_review = "🔔" if tg_logging_events.get("new_review", True) else "🔕"
    event_new_problem = "🔔" if tg_logging_events.get("new_problem", True) else "🔕"
    event_deal_status_changed = "🔔" if tg_logging_events.get("deal_status_changed", True) else "🔕"
    rows = [
        # [InlineKeyboardButton(text=f"💬 ID чата для уведомлений: {tg_logging_chat_id}", callback_data="enter_tg_logging_chat_id")],
        [
            InlineKeyboardButton(text=f"{event_new_user_message} Новое сообщение от пользователя", callback_data="switch_tg_logging_event_new_user_message"),
            InlineKeyboardButton(text=f"{event_new_system_message} Новое системное сообщение", callback_data="switch_tg_logging_event_new_system_message")
        ],
        [
            InlineKeyboardButton(text=f"{event_command_received} Получена команда", callback_data="switch_tg_logging_event_command_received")
        ],
        [
            InlineKeyboardButton(text=f"{event_new_deal} Новая сделка", callback_data="switch_tg_logging_event_new_deal"),
            InlineKeyboardButton(text=f"{event_auto_delivery} Выдача товара из автовыдачи", callback_data="switch_tg_logging_event_auto_delivery")
        ],
        [
            InlineKeyboardButton(text=f"{event_item_raised} Товар поднят", callback_data="switch_tg_logging_event_item_raised")
        ],
        [
            InlineKeyboardButton(text=f"{event_new_review} Новый отзыв", callback_data="switch_tg_logging_event_new_review"),
            InlineKeyboardButton(text=f"{event_new_problem} Новая жалоба в сделке", callback_data="switch_tg_logging_event_new_problem")
        ],
        [InlineKeyboardButton(text=f"{event_deal_status_changed} Статус сделки изменился", callback_data="switch_tg_logging_event_deal_status_changed")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.MenuPagination(page=0).pack())]
    ]
    if config["playerok"]["tg_logging"]["chat_id"]:
        rows[0].append(InlineKeyboardButton(text=f"❌💬 Очистить", callback_data="clean_tg_logging_chat_id"))
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def settings_notifications_float_text(placeholder: str):
    txt = textwrap.dedent(f"""
        ⚙️ <b>Настройки → 🔔 Уведомления</b>
        \n{placeholder}
    """)
    return txt