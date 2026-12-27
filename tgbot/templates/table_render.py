# -*- coding: utf-8 -*-
"""Движок «табличного» оформления (референс: карточки с рамками и колонками).

Рендерит тёмные карточки-таблицы в PNG (как в скриншотах GiftOffer):
шапка с иконкой, колонки «параметр | значение», разделители строк.
Если Pillow/шрифты недоступны — все функции возвращают None,
а шаблоны автоматически показывают обычный текст (fallback).
"""
import hashlib
import html
import json
import os
import re
from pathlib import Path

# ── Пути ────────────────────────────────────────────────────────────────────
_TEMPLATES_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _TEMPLATES_DIR.parent.parent
FONTS_DIR = _ROOT_DIR / "fonts"
EMOJI_DIR = FONTS_DIR / "twemoji"

_CACHE_DIR = None
def _cache_dir() -> Path:
    global _CACHE_DIR
    if _CACHE_DIR is None:
        try:
            import paths
            _CACHE_DIR = Path(paths.CACHE_DIR) / "tables"
        except Exception:
            _CACHE_DIR = _ROOT_DIR / "storage" / "cache" / "tables"
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return _CACHE_DIR

try:
    from PIL import Image, ImageDraw, ImageFont
    _PIL_OK = os.getenv("PILOTOK_IMAGE_TABLES", "0") == "1"
except Exception:
    _PIL_OK = False

# ── Палитра (тёмная тема, как в референсе) ─────────────────────────────────
CARD_BG = (20, 34, 58, 255)        # фон карточки
CARD_BORDER = (44, 69, 105, 255)    # рамка
ROW_SEP = (36, 60, 94, 255)        # разделитель строк
COL_TITLE = (137, 192, 255, 255)   # заголовки колонок
LABEL_COLOR = (202, 213, 224, 255) # левая колонка
VALUE_COLOR = (246, 250, 255, 255) # правая колонка
TITLE_COLOR = (125, 206, 255, 255) # заголовок секции

# ── Геометрия (в базовых единицах, умножаются на scale) ────────────────────
BASE_W = 760
PAD_X = 26            # внутренний отступ по бокам
PAD_TOP = 16          # отступ сверху внутри карточки
PAD_BOTTOM = 16       # отступ снизу внутри карточки
ROW_H = 49            # высота строки таблицы
HEADER_H = 44         # высота строки заголовков колонок
ROW_GAP = 4           # зазор между строками
RADIUS = 18           # радиус скругления карточки
GAP = 22              # зазор между карточками
TITLE_H = 34          # высота зоны заголовка секции
TITLE_GAP = 8         # зазор после заголовка секции
ICON = 26             # размер иконки-эмодзи
FONT_ROW = 21         # кегль строк
FONT_HEADER = 15      # кегль заголовков колонок
FONT_TITLE = 24       # кегль заголовка секции

_font_cache: dict = {}
def _font(size: int, bold: bool = False):
    key = (size, bold)
    if key not in _font_cache:
        name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
        _font_cache[key] = ImageFont.truetype(str(FONTS_DIR / name), size)
    return _font_cache[key]

_emoji_cache: dict = {}
def _emoji_img(ch: str, size: int):
    """PNG-иконка эмодзи из комплекта fonts/twemoji (по кодпоинтам)."""
    key = (ch, size)
    if key in _emoji_cache:
        return _emoji_cache[key]
    img = None
    cp = "-".join(format(ord(c), "x") for c in ch if c != "\ufe0f")
    path = EMOJI_DIR / f"{cp}.png"
    if path.is_file():
        try:
            img = Image.open(path).convert("RGBA")
            img = img.resize((size, size), Image.LANCZOS)
        except Exception:
            img = None
    _emoji_cache[key] = img
    return img

def _split_emoji(text: str):
    """Отделяет ведущий эмодзи от текста: '🌐 PlayerOK' → ('🌐', 'PlayerOK')."""
    if not text:
        return None, text
    for head in (text[:2], text[:1]):
        if head and _emoji_img(head, 10) is not None:
            return head, text[len(head):].lstrip()
    return None, text

def _text_w(draw, text, font) -> float:
    try:
        return draw.textlength(text, font=font)
    except Exception:
        return draw.textsize(text, font=font)[0]

def _truncate(draw, text, font, max_w) -> str:
    if _text_w(draw, text, font) <= max_w:
        return text
    out = text
    while out and _text_w(draw, out + "…", font) > max_w:
        out = out[:-1]
    return (out + "…") if out else "…"

def _strip_html(s: str) -> str:
    s = str(s)
    for tag in ("<b>", "</b>", "<i>", "</i>", "<code>", "</code>", "<u>", "</u>", "<tg-emoji>", "</tg-emoji>"):
        s = s.replace(tag, "")
    s = re.sub(r"<tg-emoji[^>]*>", "", s)
    try:
        return html.unescape(s)
    except Exception:
        return s

# ── Рендер ──────────────────────────────────────────────────────────────────
def render_cards(blocks: list, width: int = BASE_W) -> str | None:
    """Рисует стопку карточек-таблиц и возвращает путь к PNG (или None).

    Каждый блок: {
      "title": "Заголовок секции", "icon": "📈",   # опционально
      "header": ["Параметр", "Значение"],          # опционально
      "columns": [1.5, 1.0],                       # веса ширины колонок
      "rows": [["🌐 PlayerOK", "🟢 стабильно"], ...],
    }
    """
    if not _PIL_OK or not blocks:
        return None
    try:
        key = hashlib.md5(json.dumps({"theme": 4, "w": width, "b": blocks}, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()
        out_path = _cache_dir() / f"{key}.png"
        if out_path.is_file() and out_path.stat().st_size > 0:
            return CardImage(str(out_path), rich_html=render_rich(blocks))

        scale = 2
        W = int(width * scale)
        px = PAD_X * scale
        row_h = ROW_H * scale
        header_h = HEADER_H * scale
        row_gap = ROW_GAP * scale
        pad_top = PAD_TOP * scale
        pad_bottom = PAD_BOTTOM * scale
        gap = GAP * scale
        title_h = TITLE_H * scale
        title_gap = TITLE_GAP * scale
        icon_size = ICON * scale
        f_row = _font(FONT_ROW * scale)
        f_header = _font(FONT_HEADER * scale)
        f_title = _font(FONT_TITLE * scale, bold=True)

        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))

        # ── Точный расчёт геометрии каждой карточки ──
        layouts = []
        for b in blocks:
            rows = b.get("rows") or []
            if not rows:
                continue
            ncols = len(rows[0])
            cols = b.get("columns") or ([1.55, 1.0] if ncols == 2 else [1.0] * ncols)
            header = b.get("header")
            has_header = bool(header) and len(header) == ncols
            inner_w = W - 3 * px   # минус внутренние поля ячеек
            xs = _cols_widths(cols, inner_w)

            title_zone = 0
            if b.get("title"):
                title_zone = title_h + title_gap

            card_h = pad_top + pad_bottom
            if has_header:
                card_h += header_h + row_gap
            for row in rows:
                card_h += row_h + row_gap
            card_h -= row_gap

            layouts.append({
                "block": b, "rows": rows, "cols": cols, "xs": xs,
                "header": header if has_header else None,
                "title_zone": title_zone, "card_h": card_h,
            })

        total_h = sum(l["title_zone"] + l["card_h"] for l in layouts) + gap * (len(layouts) - 1)
        img = Image.new("RGBA", (W, total_h + 2 * pad_top), (8, 17, 34, 255))
        draw = ImageDraw.Draw(img)

        y = pad_top
        for l in layouts:
            b = l["block"]
            # заголовок секции (вне карточки)
            if l["title_zone"]:
                icon, title_txt = _split_emoji(_strip_html(b.get("title", "")))
                sec_icon = b.get("icon") or icon
                tx = px
                eimg = _emoji_img(sec_icon, icon_size) if sec_icon else None
                if eimg:
                    img.paste(eimg, (tx, y + (title_h - icon_size) // 2), eimg)
                    tx += icon_size + 10 * scale
                draw.text((tx, y + (title_h - FONT_TITLE * scale) // 2), title_txt,
                          font=f_title, fill=TITLE_COLOR)
                y += l["title_zone"]

            # карточка
            ch = l["card_h"]
            draw.rounded_rectangle([px, y, W - px, y + ch], radius=RADIUS * scale,
                                   fill=CARD_BG, outline=CARD_BORDER, width=scale)

            inner_x = px + PAD_X * scale // 2
            cy = y + pad_top

            # строка заголовков колонок
            if l["header"]:
                for i, htxt in enumerate(l["header"]):
                    if htxt is None:
                        continue
                    draw.text((inner_x + l["xs"][i], cy), _strip_html(htxt),
                              font=f_header, fill=COL_TITLE)
                cy += header_h
                draw.line([inner_x - 6 * scale, cy, W - px - PAD_X * scale // 2 + 6 * scale, cy],
                          fill=CARD_BORDER, width=scale)
                cy += row_gap

            max_col_w = [l["xs"][i + 1] - l["xs"][i] for i in range(len(l["cols"]))]
            for ri, row in enumerate(l["rows"]):
                if ri > 0:
                    draw.line([inner_x - 6 * scale, cy - row_gap // 2,
                               W - px - PAD_X * scale // 2 + 6 * scale, cy - row_gap // 2],
                              fill=ROW_SEP, width=scale)
                for ci, cell in enumerate(row):
                    cx = inner_x + l["xs"][ci]
                    raw = _strip_html(str(cell))
                    icon, txt = _split_emoji(raw)
                    if icon and ci == 0:
                        eimg = _emoji_img(icon, icon_size - 4 * scale)
                        if eimg:
                            img.paste(eimg, (int(cx), int(cy + (row_h - icon_size + 4 * scale) // 2)), eimg)
                            cx += icon_size - 4 * scale + 10 * scale
                    elif icon:
                        eimg = _emoji_img(icon, icon_size - 4 * scale)
                        if eimg:
                            img.paste(eimg, (int(cx), int(cy + (row_h - icon_size + 4 * scale) // 2)), eimg)
                            cx += icon_size - 4 * scale + 10 * scale
                    color = LABEL_COLOR if ci == 0 else VALUE_COLOR
                    featured = len(row) == 2 and not l['header'] and ci == 1
                    font = _font(FONT_ROW * scale, bold=True) if featured else f_row
                    if featured and 'Выручка' in str(row[0]):
                        color = '#5DE5C4'
                    if featured and 'Цель месяца' in str(row[0]):
                        match = re.fullmatch(r'(\d+(?:[.,]\d+)?)%', txt)
                        if match:
                            ratio = min(1, float(match[1].replace(',', '.')) / 100)
                            left = cx + _text_w(draw, txt, font) + 18 * scale
                            right = W - inner_x - 10 * scale
                            mid = cy + row_h // 2
                            if right - left > 45 * scale:
                                for frac, shade in [(1, '#304968'), (ratio, '#52C5FF')]:
                                    if frac:
                                        draw.rounded_rectangle((left, mid-5*scale, left+frac*(right-left), mid+5*scale), radius=5*scale, fill=shade)
                    max_w = max_col_w[ci] - (cx - inner_x - l["xs"][ci]) - 6 * scale
                    draw.text((cx, cy + (row_h - FONT_ROW * scale) // 2),
                              _truncate(draw, txt, font, max_w), font=font, fill=color)
                cy += row_h + row_gap

            y += ch + gap

        img.save(out_path, "PNG")
        return CardImage(str(out_path), rich_html=render_rich(blocks))
    except Exception:
        return None

def _cols_widths(weights, avail):
    s = sum(weights)
    xs = []
    x = 0.0
    for w in weights:
        xs.append(x)
        x += avail * w / s
    xs.append(x)
    return xs

# ── Хелперы для шаблонов ────────────────────────────────────────────────────
def kv_card(icon: str, title: str, pairs: list, header=("Параметр", "Значение"),
            columns=(1.55, 1.0)) -> dict:
    """Карточка «параметр — значение» из списка пар (label, value)."""
    return {
        "icon": icon,
        "title": title,
        "header": list(header) if header else None,
        "columns": list(columns),
        "rows": [[str(a), str(b)] for a, b in pairs],
    }

def grid_card(header: list, columns: list, rows: list, icon=None, title=None) -> dict:
    """Карточка с N колонками (например, «Срок | Stars | USDT | TON»)."""
    return {"icon": icon, "title": title, "header": header, "columns": columns, "rows": rows}


# ── RichText: текст сообщения + картинка-таблица ────────────────────────────
class CardImage(str):
    """Путь к PNG-карточке + нативная rich-версия (.rich_html — HTML таблицы)."""
    rich_html = None
    def __new__(cls, path, rich_html=None):
        self = super().__new__(cls, path)
        self.path = path
        self.rich_html = rich_html
        return self


class RichText(str):
    """Строка HTML + картинка (.image → путь PNG) + нативная rich-версия (.rich_html)."""
    image = None
    rich_html = None
    def __new__(cls, text, image=None, rich_html=None):
        self = super().__new__(cls, text)
        if isinstance(image, CardImage):
            rich_html = rich_html or image.rich_html
            image = image.path
        self.image = image
        self.rich_html = rich_html
        return self


def render_rich(blocks: list) -> str | None:
    """Нативная rich-версия карточек: <h4> + <table bordered striped> (Bot API 10.1).

    Telegram рисует таблицу сам — чётче картинки, работает и в старых клиентах.
    Если API не примет rich — отправка откатится на PNG-карточку (render_cards).
    """
    if not blocks:
        return None
    parts = []
    for b in blocks:
        rows = b.get("rows") or []
        if not rows:
            continue
        icon = str(b.get("icon") or "").strip()
        title = str(b.get("title") or "").strip()
        head = f"{icon} {title}" if icon and title else (title or icon)
        if head:
            parts.append(f"<h4>{html.escape(head)}</h4>")
        table = ["<table bordered striped>"]
        header = b.get("header")
        if header:
            table.append("<tr>" + "".join(f"<th>{html.escape(str(c))}</th>" for c in header) + "</tr>")
        for row in rows:
            table.append("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>")
        table.append("</table>")
        parts.append("\n".join(table))
    return "\n".join(parts) if parts else None
