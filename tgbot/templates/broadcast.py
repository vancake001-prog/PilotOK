"""📣 Рассылка покупателям: выбор аудитории → текст → предпросмотр → отправка."""
from __future__ import annotations

import html

from aiogram.types import InlineKeyboardMarkup

from .menu import _ib

# ЖЁСТКИЕ лимиты (защита от бана Playerok): не менять без острой нужды
MAX_RECIPIENTS = 50
MIN_LEN = 5
MAX_LEN = 1000

AUD_LABELS = {20: "🔥 Последние 20 чатов", MAX_RECIPIENTS: f"👥 Последние {MAX_RECIPIENTS} чатов"}


def broadcast_menu_text() -> str:
    return (
        "📣 <b>Рассылка</b>\n\n"
        "Сообщение получат твои покупатели — в личные чаты Playerok.\n"
        "⚠️ <i>Не спамь: Playerok может ограничить аккаунт. Пауза 2 сек между сообщениями, максимум 50 за раз.</i>\n\n"
        "Выбери, кому отправим ↓"
    )


def broadcast_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib("Последние 20 чатов", "broadcast_aud_20", "🔥")],
        [_ib(f"Последние {MAX_RECIPIENTS} чатов", "broadcast_aud_50", "👥")],
        [_ib("Отмена", "broadcast_cancel", "❌")],
    ])


def broadcast_prompt_text(aud_label: str) -> str:
    return (
        f"✉️ Пришли текст одним сообщением ({MIN_LEN}–{MAX_LEN} символов)\n"
        f"🖼 Или фото — подпись станет текстом (можно и без неё)\n\n"
        f"Аудитория: {aud_label}"
    )


def broadcast_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib("Отмена", "broadcast_cancel", "❌")],
    ])


def broadcast_empty_text() -> str:
    return (
        "😔 <b>Подходящих чатов не нашлось.</b>\n\n"
        "Напиши покупателю первым — и он появится здесь."
    )


def broadcast_preview_text(text: str, aud_label: str, count: int, photo: bool = False) -> str:
    photo_line = "🖼 <b>Отправляем с картинкой</b>\n" if photo else ""
    body = html.escape(text) if text else "<i>(без текста — только картинка)</i>"
    return (
        "📣 <b>Предпросмотр рассылки</b>\n\n"
        f"Аудитория: {aud_label}\n"
        f"Получателей: <b>{count}</b>\n"
        f"{photo_line}\n"
        f"<blockquote>{body}</blockquote>\n\n"
        "Отправляем? Пауза 2 сек между сообщениями."
    )


def broadcast_preview_kb(count: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_ib(f"📤 Отправить всем ({count})", "broadcast_confirm")],
        [_ib("Отмена", "broadcast_cancel", "❌")],
    ])


def broadcast_progress_text(sent: int, failed: int, total: int) -> str:
    done = sent + failed
    return (
        "📤 <b>Отправка…</b>\n\n"
        f"Прогресс: {done}/{total}\n"
        f"✅ Успешно: {sent}\n"
        f"❌ Не удалось: {failed}"
    )


def broadcast_done_text(sent: int, failed: int) -> str:
    tail = ""
    if failed:
        tail = "\n\n<i>Ошибки обычно = удалённый чат или лимит Playerok.</i>"
    return (
        "✅ <b>Рассылка завершена!</b>\n\n"
        f"Отправлено: <b>{sent}</b>\n"
        f"Не удалось: <b>{failed}</b>"
        + tail
    )
