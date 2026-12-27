# -*- coding: utf-8 -*-
"""
🧩 Rich-сообщения (Telegram Bot API 10.1) для PilotOK.

Нативные Telegram-таблицы и абзацы: send_rich_message с HTML (p, b, i, code,
<table bordered striped>). Если сервер/клиент не поддерживает rich — тихий
фоллбэк на обычное сообщение: таблица превращается в строки «• a — b».
"""
import html as _html

from aiogram.exceptions import TelegramBadRequest, TelegramNotFound
from aiogram.types import InlineKeyboardMarkup

_RICH_OK = True


def esc(s) -> str:
    """html.escape для вставки в rich/plain."""
    return _html.escape(str(s if s is not None else ""), quote=False)


def table_fragment(rows, headers=None, bordered: bool = True, striped: bool = True) -> str:
    """HTML-фрагмент <table bordered striped> для rich-сообщения.

    rows: список списков ячеек (str). Ячейки уже с html-разметкой (<b>, <code>),
    текст внутри надо экранировать esc() заранее.
    """
    attrs = []
    if bordered:
        attrs.append("bordered")
    if striped:
        attrs.append("striped")
    tag = "<table " + " ".join(attrs) + ">" if attrs else "<table>"
    parts = [tag]
    if headers:
        parts.append("<tr>" + "".join(f"<td><b>{h}</b></td>" for h in headers) + "</tr>")
    for row in rows:
        cells = "".join(f"<td>{c}</td>" for c in row)
        parts.append(f"<tr>{cells}</tr>")
    parts.append("</table>")
    return "".join(parts)


def plain_table(rows, headers=None) -> str:
    """Текстовое представление таблицы для фоллбэка: «• a — b»."""
    lines = []
    if headers:
        lines.append("<b>" + " · ".join(headers) + "</b>")
    for row in rows:
        cells = [str(c) for c in row]
        lines.append("• " + " — ".join(cells))
    return "\n".join(lines)


def rich_doc(paragraphs, table_html: str = "") -> str:
    """Собирает rich-HTML: абзацы + (опционально) таблица."""
    parts = [f"<p>{p}</p>" for p in paragraphs if p]
    if table_html:
        parts.append(table_html)
    return "".join(parts)


async def send_rich_or_plain(bot, chat_id, rich_html: str, plain_text: str,
                             reply_markup: InlineKeyboardMarkup | None = None):
    """Отправка rich-сообщения с фоллбэком на обычное. Возвращает Message или None."""
    global _RICH_OK
    if _RICH_OK:
        try:
            from aiogram.types import InputRichMessage
            return await bot.send_rich_message(
                chat_id, rich_message=InputRichMessage(html=rich_html), reply_markup=reply_markup
            )
        except (TelegramBadRequest, TelegramNotFound):
            # rich недоступен на этом сервере/чите — дальше сразу обычные сообщения
            _RICH_OK = False
        except Exception:
            pass  # сетевой сбой — rich не отключаем
    try:
        return await bot.send_message(chat_id, plain_text, parse_mode="HTML", reply_markup=reply_markup)
    except Exception:
        return None


def reset_rich_flag() -> None:
    """Для тестов: вернуть состояние rich в исходное."""
    global _RICH_OK
    _RICH_OK = True


def rich_available() -> bool:
    return _RICH_OK
