import textwrap
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card


def settings_users_text():
    config = sett.get("config")
    password_auth_enabled = config["telegram"]["bot"].get("password_auth_enabled", True)
    users = config["telegram"]["bot"].get("signed_users", [])

    pairs = [("🔐 Вход по паролю", "🟢 Включён" if password_auth_enabled else "🔴 Выключен"),
             ("👥 Пользователей", str(len(users)))]
    caption = (
        "👥 <b>Пользователи</b>\n\n"
        + ("<b>Авторизованные:</b>\n" + "\n".join(f"👤 <code>{u}</code>" for u in users)
           if users else "❌ Нет авторизованных пользователей")
        + "\n\nВыберите действие ↓"
    )
    try:
        img = render_cards([kv_card("👥", "Доступ", pairs)])
        if img:
            return RichText(caption, img)
    except Exception:
        pass
    lines = [
        "👥 <b>Пользователи</b>",
        "",
        f"🔐 <b>Вход по паролю:</b> {'🟢 включён' if password_auth_enabled else '🔴 выключен'}",
        "",
        f"<b>Авторизованные пользователи ({len(users)}):</b>",
    ]
    if users:
        for u in users:
            lines.append(f"👤 <code>{u}</code>")
    else:
        lines.append("❌ Нет авторизованных пользователей")
    lines += ["", "Выберите действие ↓"]
    return "\n".join(lines)


def settings_users_kb():
    config = sett.get("config")
    password_auth_enabled = config["telegram"]["bot"].get("password_auth_enabled", True)
    users = config["telegram"]["bot"].get("signed_users", [])
    
    builder = InlineKeyboardBuilder()
    
    # Add password auth toggle
    password_status = "🟢 Включен" if password_auth_enabled else "🔴 Выключен"
    builder.row(
        InlineKeyboardButton(
            text=f"🔐 Вход по паролю: {password_status}", 
            callback_data="switch_password_auth_enabled"
        )
    )
    
    # Add user management buttons
    if users:
        for user_id in users:
            builder.row(
                InlineKeyboardButton(
                    text=f"❌ Удалить пользователя {user_id}",
                    callback_data=f"remove_user:{user_id}"
                )
            )
    
    # Add navigation buttons
    builder.row(
        InlineKeyboardButton(
            text="⬅️ Назад",
            callback_data=calls.MenuPagination(page=1).pack()
        )
    )
    
    return builder.as_markup()


def settings_users_float_text(placeholder: str):
    return textwrap.dedent(f"""
        ⚙️ <b>Настройки → 👥 Управление пользователями</b>
        \n{placeholder}
    """)
