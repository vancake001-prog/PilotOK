import textwrap
from html import escape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from core.auto_deliveries import (
    AUTO_DELIVERY_KIND_MULTI,
    DEFAULT_MULTI_FORMAT,
    normalize_auto_deliveries,
    render_multi_delivery,
    render_static_delivery,
)
from core.chat_images import MAX_IMAGES, missing_refs, normalize_refs
from plbot.placeholders import placeholders_help
from settings import Settings as sett

from .. import callback_datas as calls
from .table_render import RichText, render_cards, kv_card
def _cut(v, n=42):
    v = str(v)
    return v if len(v) <= n else v[:n - 1] + "…"



_PREVIEW_VALUES = dict(
    username="Покупатель",
    deal_id="00000000-0000-0000-0000-000000000000",
    deal_item_name="Название товара",
    deal_item_price=100,
)
_PREVIEW_LIMIT = 1500
_EXPORT_HINT = "📤 <b>Выгрузить</b> — сохранить эту авто-выдачу в файл (.txt / .json) или получить её товары текстом."
_IMAGES_HINT = f"🖼 <b>Картинки</b> — прикрепить до {MAX_IMAGES} картинок, они уйдут покупателю вместе с выдачей."


def _cut_preview(text: str) -> str:
    return text if len(text) <= _PREVIEW_LIMIT else text[:_PREVIEW_LIMIT].rstrip() + "…"


def line_break_hint() -> str:
    """Подсказка, как сделать перенос строки внутри одной строки товара."""
    return (
        "↩️ <b>Перенос строки внутри товара:</b> напишите <code>\\n</code> — "
        "покупатель получит текст с новой строки.\n"
        "Пример: <code>Логин: abc\\nПароль: 123</code> → придёт двумя строками."
    )


def multi_format_hint() -> str:
    return (
        "🧩 <b>Формат выдачи</b> — текст, который получит покупатель. "
        "Вместо <code>{good}</code> подставится строка товара.\n"
        "Можно писать в несколько строк или использовать <code>\\n</code>.\n\n"
        f"{placeholders_help('multi')}"
    )


def multi_format_preview(fmt: str, sample_good: str | None) -> str:
    """HTML-превью того, что получит покупатель (на первой строке товара)."""
    good = sample_good if sample_good else "ПРИМЕР-КЛЮЧА-123"
    rendered = render_multi_delivery(fmt, good, **_PREVIEW_VALUES)
    return f"👀 <b>Так увидит покупатель:</b>\n<blockquote>{escape(_cut_preview(rendered))}</blockquote>"


def static_message_preview(message: str) -> str:
    rendered = render_static_delivery(str(message or "").splitlines(), **_PREVIEW_VALUES)
    return f"👀 <b>Так увидит покупатель:</b>\n<blockquote>{escape(_cut_preview(rendered))}</blockquote>"


def new_multi_format_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"✅ Оставить «{DEFAULT_MULTI_FORMAT}»", callback_data="use_default_multi_format")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="enter_new_auto_delivery")],
    ])


def _format_keyphrases(keyphrases: list[str]) -> str:
    if not keyphrases:
        return "❌ Не задано"
    return "</code>, <code>".join(escape(phrase) for phrase in keyphrases)


def _images_line(delivery: dict) -> str:
    refs = normalize_refs(delivery.get("images"))
    line = f"🖼 <b>Картинки:</b> <code>{len(refs)}</code> из {MAX_IMAGES}"
    lost = len(missing_refs(refs))
    if lost:
        line += f" (⚠️ не найдено файлов: {lost})"
    return line


def settings_deliv_page_text(index: int):
    auto_deliveries = normalize_auto_deliveries(sett.get("auto_deliveries") or [])
    if index < 0 or index >= len(auto_deliveries):
        return "❌ Авто-выдача не найдена"

    delivery = auto_deliveries[index]
    keyphrases = _format_keyphrases(delivery.get("keyphrases", []))
    enabled = "🟢 Включено" if delivery.get("enabled", True) else "🔴 Выключено"
    is_multi = delivery.get("kind") == AUTO_DELIVERY_KIND_MULTI

    if is_multi:
        items = delivery.get("items", [])
        next_item = escape(_cut_preview(items[0])) if items else "❌ Список пуст"
        preview_block = multi_format_preview(delivery.get("format", ""), items[0]) if items else ""
    else:
        message_lines = delivery.get("message", [])
        preview_block = static_message_preview("\n".join(message_lines)) if message_lines else ""

    caption = (
        "✏️ <b>Редактирование авто-выдачи</b>\n\n"
        + (f"<b>Предпросмотр первого товара:</b>\n<blockquote>{next_item if is_multi else ''}</blockquote>\n" if is_multi else "")
        + (f"<b>Шаблон сообщения:</b>\n<blockquote>{escape(chr(10).join(message_lines))}</blockquote>\n" if (not is_multi and message_lines) else "")
        + f"{_images_line(delivery)}\n\n"
        f"{_IMAGES_HINT}\n{_EXPORT_HINT}\n\n"
        "Выберите параметр для изменения ↓"
    ).replace("\n\n\n", "\n\n")

    try:
        rows = [
            ("Тип", "📦 Мульти" if is_multi else "🧾 Обычная"),
            ("Статус", enabled),
            ("🔑 Ключевые фразы", _cut(keyphrases, 36)),
        ]
        if is_multi:
            items = delivery.get("items", [])
            rows += [
                ("📦 Осталось товаров", str(len(items))),
                ("📤 Выдано всего", str(delivery.get("issued_total", 0))),
                ("📊 Выдано в партии", str(delivery.get("issued_current_batch", 0))),
            ]
        else:
            rows.append(("💬 Шаблон сообщения", "задан" if message_lines else "❌ Не задан"))
        img = render_cards([kv_card("🚀", "Правило выдачи", rows)])
        if img:
            return RichText(caption, img)
    except Exception:
        pass

    # Fallback без Pillow
    keyphrases_html = f"<code>{escape(keyphrases)}</code>"
    if is_multi:
        items = delivery.get("items", [])
        lines = [
            "✏️ <b>Редактирование авто-выдачи</b>",
            "",
            f"<blockquote>Тип: 📦 МУЛЬТИ\nСтатус: {enabled}\nКлючевые фразы: {keyphrases_html}\n"
            f"Осталось товаров: {len(items)}\nВыдано всего: {delivery.get('issued_total', 0)}</blockquote>",
            f"🔜 <b>Следующий товар:</b> <blockquote>{next_item}</blockquote>",
            _images_line(delivery),
        ]
    else:
        message_lines = delivery.get("message", [])
        message = "\n".join(escape(line) for line in message_lines) or "❌ Не задано"
        lines = [
            "✏️ <b>Редактирование авто-выдачи</b>",
            "",
            f"<blockquote>Тип: 🧾 ОБЫЧНАЯ\nСтатус: {enabled}\nКлючевые фразы: {keyphrases_html}\n"
            f"Шаблон: {'задан' if message_lines else '❌ Не задано'}</blockquote>",
            f"💬 <b>Шаблон сообщения:</b> <blockquote>{message}</blockquote>",
            _images_line(delivery),
        ]
    lines += ["", _IMAGES_HINT, _EXPORT_HINT, "", "Выберите параметр для изменения ↓"]
    return "\n".join(lines)


def settings_deliv_page_kb(index: int, page: int = 0):
    auto_deliveries = normalize_auto_deliveries(sett.get("auto_deliveries") or [])
    if index < 0 or index >= len(auto_deliveries):
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.AutoDeliveriesPagination(page=page).pack())]
            ]
        )

    delivery = auto_deliveries[index]
    keyphrases = ", ".join(delivery.get("keyphrases", [])) or "❌ Не задано"
    enabled = delivery.get("enabled", True)
    toggle_text = "🟢 Включено" if enabled else "🔴 Выключено"

    rows = [
        [InlineKeyboardButton(text=toggle_text, callback_data="switch_auto_delivery_enabled")],
        [InlineKeyboardButton(text=f"🔑 Ключевые фразы: {keyphrases}", callback_data="enter_auto_delivery_keyphrases")],
    ]

    if delivery.get("kind") == AUTO_DELIVERY_KIND_MULTI:
        rows.append([InlineKeyboardButton(text="🧩 Формат выдачи", callback_data="enter_auto_delivery_format")])
        rows.append([InlineKeyboardButton(text="➕ Добавить товары", callback_data="enter_auto_delivery_add_items")])
        rows.append([InlineKeyboardButton(text="♻️ Обновить товары", callback_data="enter_auto_delivery_replace_items")])
    else:
        message = "\n".join(delivery.get("message", [])) or "❌ Не задано"
        rows.append([InlineKeyboardButton(text=f"💬 Сообщение: {message}", callback_data="enter_auto_delivery_message")])

    images_count = len(normalize_refs(delivery.get("images")))
    rows.append([InlineKeyboardButton(
        text=f"🖼 Картинки ({images_count}/{MAX_IMAGES})",
        callback_data=calls.ChatImagesAction(owner="ad", key=str(index), action="open").pack(),
    )])
    rows.append([InlineKeyboardButton(text="📤 Выгрузить", callback_data="adt_one")])
    rows.append([InlineKeyboardButton(text="🗑️ Удалить авто-выдачу", callback_data="confirm_deleting_auto_delivery")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.AutoDeliveriesPagination(page=page).pack())])

    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    return kb


def settings_deliv_page_float_text(placeholder: str):
    txt = textwrap.dedent(
        f"""
        ✏️ <b>Редактирование авто-выдачи</b>
        \n{placeholder}
    """
    )
    return txt
