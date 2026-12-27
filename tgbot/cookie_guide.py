from __future__ import annotations


COOKIE_SUPPORTED_INPUTS_TEXT = "ПОДДЕРЖИВАЕМЫЕ ФОРМАТЫ: ТЕКСТ, .TXT, .JSON, .HAR, CURL (из F12)."

COOKIE_COLLECTION_GUIDE_TEXT = (
    "ГАЙД НА УСТАНОВКУ КУКИ PLAYEROK\n\n"
    "СПОСОБ 1 - ЧЕРЕЗ F12 (ПРОЩЕ, БЕЗ РАСШИРЕНИЙ)\n"
    "1) ЗАХОДИМ НА PLAYEROK - АВТОРИЗУЕМСЯ В СВОЁМ АККАУНТЕ И ОБНОВЛЯЕМ СТРАНИЦУ\n"
    "2) ЖМЁМ F12 -> ВКЛАДКА CONSOLE (КОНСОЛЬ)\n"
    "3) ПИШЕМ: document.cookie  ->  ENTER\n"
    "4) КОПИРУЕМ ТО, ЧТО ВЫВЕЛОСЬ, И ОТПРАВЛЯЕМ БОТУ\n\n"
    "ЕСЛИ В CONSOLE ПУСТО - СПОСОБ 2:\n"
    "1) F12 -> ВКЛАДКА NETWORK (СЕТЬ) -> ОБНОВЛЯЕМ СТРАНИЦУ\n"
    "2) КЛИКАЕМ НА ЛЮБОЙ ЗАПРОС К PLAYEROK.COM\n"
    "3) ВКЛАДКА HEADERS -> СТРОКА COOKIE -> КОПИРУЕМ ВСЁ ПОСЛЕ 'COOKIE:'\n"
    "   ИЛИ ПКМ ПО ЗАПРОСУ -> COPY -> COPY AS CURL - ПРИСЫЛАЕМ КАК ЕСТЬ\n\n"
    "СПОСОБ 3 - ЧЕРЕЗ РАСШИРЕНИЕ Cookie Manager\n"
    "https://chromewebstore.google.com/detail/cookie-manager/kbnfbcpkiaganjpcanopcgeoehkleeck\n"
    "ЗАХОДИМ НА PLAYEROK - АВТОРИЗУЕМСЯ - ИКОНКА РАСШИРЕНИЯ - КНОПКА Export\n"
    "СКАЧАННЫЙ ФАЙЛ ОТПРАВЛЯЕМ БОТУ В ТГ!!!"
)


def build_cookie_collection_instruction(title: str | None = None) -> str:
    parts: list[str] = []
    if title:
        parts.append(str(title).strip())
    parts.append(COOKIE_SUPPORTED_INPUTS_TEXT)
    parts.append(COOKIE_COLLECTION_GUIDE_TEXT)
    return "\n\n".join(parts)


def build_cookie_parse_error_text(reason: str) -> str:
    error_reason = str(reason or "").strip() or "Не удалось распознать cookies."
    if not error_reason.startswith("❌"):
        error_reason = f"❌ {error_reason}"
    return "\n\n".join([error_reason, COOKIE_SUPPORTED_INPUTS_TEXT, COOKIE_COLLECTION_GUIDE_TEXT])
