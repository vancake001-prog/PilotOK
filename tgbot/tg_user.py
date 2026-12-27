# -*- coding: utf-8 -*-
"""
🔐 Telegram-сессия владельца (MTProto / Telethon) для PilotOK.

Зачем: Bot API (обычный бот) не умеет резолвить чужие @юзернеймы и слать
подарки людям, которые не стартовали бота. А обычный АККАУНТ — умеет.
Этот модуль даёт плагинам возможности от имени аккаунта владельца:

  • резолвить @юзернейм / ID → кто это;
  • отправлять Telegram-подарки (Star Gifts) за звёзды аккаунта;
  • смотреть баланс звёзд и каталог доступных подарков.

Как работает под капотом:
  • Telethon крутится на СВОЁМ фоновом asyncio-loop'е в отдельном потоке —
    вызывать функции можно из любого места бота (синхронный API);
  • вход: login_start → login_code → (login_password) — сессия сохраняется
    ТОЛЬКО локально в bot_settings/tg_user.json (никогда не заливается никуда).
"""
import asyncio
import json
import logging
import os
import threading
import time

logger = logging.getLogger("tg_user")

CREDS_PATH = os.path.join("bot_settings", "tg_user.json")

_client = None                 # авторизованный TelegramClient (синглтон)
_client_lock = threading.Lock()
_login = {}                    # слот текущего входа: client/phone/api_id/api_hash
_ME_NAME = ""                  # кэш @юзернейма аккаунта (для чеков/отчётов)

_loop = None
_loop_lock = threading.Lock()

_NO_TELETHON = "Telethon не установлен — пере-запусти Setup.bat (он обновит библиотеки)"


class TgUserError(Exception):
    """Понятная человеку ошибка Telegram-сессии."""


# ── Фоновый loop ─────────────────────────────────────────────────────────────


def _ensure_loop() -> asyncio.AbstractEventLoop:
    global _loop
    with _loop_lock:
        if _loop is not None and _loop.is_running():
            return _loop
        ready = threading.Event()

        def _run():
            global _loop
            _loop = asyncio.new_event_loop()
            asyncio.set_event_loop(_loop)
            ready.set()
            _loop.run_forever()

        threading.Thread(target=_run, daemon=True, name="pilotok-tguser").start()
        ready.wait(5)
        if _loop is None:
            raise TgUserError("Не удалось запустить фоновый поток Telegram-сессии")
        return _loop


def _call(coro, timeout: float = 90):
    loop = _ensure_loop()
    return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)


# ── Учётные данные ───────────────────────────────────────────────────────────


def get_credentials() -> dict | None:
    try:
        with open(CREDS_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if not data.get("session") or not data.get("api_id") or not data.get("api_hash"):
        return None
    return data


def has_credentials() -> bool:
    return get_credentials() is not None


def save_credentials(api_id: int, api_hash: str, session: str) -> None:
    os.makedirs(os.path.dirname(CREDS_PATH), exist_ok=True)
    with open(CREDS_PATH, "w", encoding="utf-8") as f:
        json.dump({"api_id": int(api_id), "api_hash": str(api_hash), "session": str(session)}, f)


def clear_credentials() -> None:
    global _client
    with _client_lock:
        _client = None
    try:
        if os.path.exists(CREDS_PATH):
            os.remove(CREDS_PATH)
    except Exception as e:
        logger.warning("Не удалось удалить tg_user.json: %s", e)


# ── Клиент ───────────────────────────────────────────────────────────────────


def _friendly(e: Exception) -> str:
    name = type(e).__name__
    text = str(e)
    mapping = {
        "ApiIdInvalidError": "api_id / api_hash неверные — возьми их заново на my.telegram.org → API development tools",
        "ApiIdPublishedFloodError": "эти api_id/api_hash заблокированы — создай новое приложение на my.telegram.org",
        "PhoneNumberInvalidError": "телефон неверен — нужен формат +79991234567",
        "PhoneNumberUnoccupiedError": "на этот номер аккаунт не зарегистрирован",
        "PhoneCodeInvalidError": "код неверный — проверь код в Telegram",
        "PhoneCodeExpiredError": "код истёк — начни вход заново (/tglogin)",
        "PasswordHashInvalidError": "пароль 2FA неверный",
        "FloodWaitError": f"слишком много попыток — подожди {getattr(e, 'seconds', 60) or 60} сек и попробуй снова",
        "AuthKeyUnregisteredError": "сессия недействительна — перелогинься (/tglogin)",
        "AuthKeyDuplicatedError": "сессия используется другим устройством — перелогинься (/tglogin)",
        "ValueError": "не удалось найти аккаунт — проверь @юзернейм (проси покупателя оставить @юз в комментарии)",
    }
    for key, msg in mapping.items():
        if name == key:
            return msg
    if "Could not find the input entity" in text or "Cannot find any entity" in text:
        return "аккаунт не найден — проси покупателя оставить @юзернейм (по одному ID Telegram не ищет)"
    if "not enough stars" in text.lower() or "balance" in text.lower() and "low" in text.lower():
        return "не хватает звёзд на аккаунте — пополни звёзды (Telegram → подарки)"
    return text[:160] or name


async def _get_client():
    """Синглтон клиента, привязанный к фоновому loop'у."""
    global _client
    if _client is not None:
        if not _client.is_connected():
            await _client.connect()
        return _client
    creds = get_credentials()
    if not creds:
        raise TgUserError("Telegram-сессия не подключена — /tglogin")
    try:
        from telethon import TelegramClient
        from telethon.sessions import StringSession
    except ImportError:
        raise TgUserError(_NO_TELETHON)
    client = TelegramClient(StringSession(creds["session"]), int(creds["api_id"]), int(creds["api_hash"]))
    await client.connect()
    if not await client.is_user_authorized():
        _client = client
        clear_credentials()
        raise TgUserError("сессия истекла — перелогинься (/tglogin)")
    with _client_lock:
        _client = client
    return client


def reset_client() -> None:
    """Сбросить клиент (после логина/логаута); соединения закроются сами по GC."""
    global _client
    with _client_lock:
        old, _client = _client, None
    if old is not None:
        try:
            _call(old.disconnect(), 15)
        except Exception:
            pass


# ── Публичные операции (синхронный API, безопасны из любого потока) ──────────


def status() -> dict:
    """{'ok': bool, 'username': str, 'stars': int, 'error': str} — кто мы и баланс звёзд."""
    def _run():
        async def _a():
            global _ME_NAME
            client = await _get_client()
            me = await client.get_me()
            _ME_NAME = str(getattr(me, "username", "") or "")
            stars = 0
            try:
                from telethon.tl.functions.payments import GetStarsStatusRequest
                res = await client(GetStarsStatusRequest(peer="me"))
                bal = getattr(res, "balance", None)
                stars = int(getattr(bal, "amount", 0) or 0)
            except Exception as e:
                logger.debug("Баланс звёзд не получен: %s", e)
        return {"ok": True, "username": str(getattr(me, "username", "") or ""), "stars": stars, "error": ""}
        return _call(_a(), 45)

    if not has_credentials():
        return {"ok": False, "username": "", "stars": 0, "error": "сессия не подключена — /tglogin"}


def cached_username() -> str:
    """@юзернейм аккаунта из последней проверки/логина (без сети)."""
    return _ME_NAME
    try:
        return _run()
    except Exception as e:
        return {"ok": False, "username": "", "stars": 0, "error": _friendly(e) if isinstance(e, TgUserError) else f"{type(e).__name__}: {e}"[:140]}


def resolve_username(username: str) -> dict:
    """@юзернейм → {'id': int, 'username': str, 'name': str}."""
    handle = str(username or "").strip().lstrip("@")
    if not handle:
        raise TgUserError("пустой юзернейм")

    async def _a():
        client = await _get_client()
        user = await client.get_entity(handle)
        return {
            "id": int(getattr(user, "id", 0) or 0),
            "username": str(getattr(user, "username", "") or handle),
            "name": " ".join(x for x in (getattr(user, "first_name", ""), getattr(user, "last_name", "")) if x),
        }

    try:
        return _call(_a(), 45)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def resolve_id(user_id: int) -> dict:
    """Числовой ID → {'id', 'username', 'name'} (если аккаунт известен сессии)."""
    async def _a():
        from telethon.tl.types import PeerUser
        client = await _get_client()
        user = await client.get_entity(PeerUser(int(user_id)))
        return {
            "id": int(getattr(user, "id", 0) or 0),
            "username": str(getattr(user, "username", "") or ""),
            "name": " ".join(x for x in (getattr(user, "first_name", ""), getattr(user, "last_name", "")) if x),
        }

    try:
        return _call(_a(), 45)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def stars_balance() -> int:
    async def _a():
        from telethon.tl.functions.payments import GetStarsStatusRequest
        client = await _get_client()
        res = await client(GetStarsStatusRequest(peer="me"))
        return int(getattr(getattr(res, "balance", None), "amount", 0) or 0)

    try:
        return _call(_a(), 30)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def list_gifts() -> list[dict]:
    """Каталог подарков: [{'id': int, 'star_count': int, 'emoji': str}], по цене ↑."""
    async def _a():
        from telethon.tl.functions.payments import GetStarGiftsRequest
        client = await _get_client()
        res = await client(GetStarGiftsRequest(hash=0))
        gifts = []
        for g in getattr(res, "gifts", []) or []:
            emoji = "🎁"
            try:
                from telethon.tl.types import DocumentAttributeSticker
                doc = getattr(g, "sticker", None)
                for attr in getattr(doc, "attributes", []) or []:
                    if isinstance(attr, DocumentAttributeSticker) and getattr(attr, "alt", ""):
                        emoji = attr.alt[:8] or emoji
                        break
            except Exception:
                pass
            gifts.append({
                "id": int(getattr(g, "id", 0) or 0),
                "star_count": int(getattr(g, "star_count", 0) or 0),
                "emoji": emoji,
            })
        gifts.sort(key=lambda x: (x["star_count"], x["id"]))
        return gifts

    try:
        return _call(_a(), 60)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def send_gift(handle: str | None = None, user_id: int | None = None, gift_id: int = 0,
              gift_text: str = "") -> dict:
    """Отправить Star Gift получателю. Возвращает {'user_id', 'username', 'name', 'stars_left'}."""
    async def _a():
        from telethon.tl.functions.payments import GetPaymentFormRequest, SendStarsFormRequest
        from telethon.tl.types import InputInvoiceStarGift, TextWithEntities, PeerUser
        client = await _get_client()

        # 1) кто получатель
        if user_id:
            from telethon.tl.types import InputPeerUser
            try:
                entity = await client.get_input_entity(PeerUser(int(user_id)))
            except Exception:
                entity = await client.get_entity(PeerUser(int(user_id)))
        else:
            entity = await client.get_entity(str(handle or "").strip().lstrip("@"))
        uid = int(getattr(entity, "user_id", None) or getattr(entity, "id", 0) or 0)

        # 2) хватает ли звёзд
        from telethon.tl.functions.payments import GetStarsStatusRequest
        st = await client(GetStarsStatusRequest(peer="me"))
        balance = int(getattr(getattr(st, "balance", None), "amount", 0) or 0)
        gift_price = 0
        try:
            from telethon.tl.functions.payments import GetStarGiftsRequest
            cat = await client(GetStarGiftsRequest(hash=0))
            for g in getattr(cat, "gifts", []) or []:
                if int(getattr(g, "id", 0) or 0) == int(gift_id):
                    gift_price = int(getattr(g, "star_count", 0) or 0)
                    break
        except Exception:
            pass
        if gift_price and balance < gift_price:
            raise TgUserError(f"не хватает звёзд: на аккаунте {balance}★, подарок стоит {gift_price}★ — пополни звёзды")

        # 3) отправка
        invoice = InputInvoiceStarGift(
            peer=entity,
            gift_id=int(gift_id),
            message=TextWithEntities(gift_text, []) if (gift_text or "").strip() else None,
        )
        form = await client(GetPaymentFormRequest(invoice=invoice))
        result = await client(SendStarsFormRequest(form_id=int(getattr(form, "form_id", 0) or 0), invoice=invoice))
        checkout = str(getattr(result, "checkout_url", "") or "")
        if checkout:
            raise TgUserError("Telegram запросил внешнюю оплату — проверь звёзды на аккаунте")

        left = 0
        try:
            st2 = await client(GetStarsStatusRequest(peer="me"))
            left = int(getattr(getattr(st2, "balance", None), "amount", 0) or 0)
        except Exception:
            pass
        return {
            "user_id": uid,
            "username": str(getattr(entity, "username", "") or handle or ""),
            "name": " ".join(x for x in (getattr(entity, "first_name", ""), getattr(entity, "last_name", "")) if x),
            "stars_left": left,
            "gift_price": gift_price,
        }

    try:
        return _call(_a(), 120)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


# ── Вход (логин-поток) ───────────────────────────────────────────────────────


def login_start(api_id: int, api_hash: str, phone: str) -> str:
    """Шаг 1: создать клиент и отправить код. Возвращает 'code'."""
    async def _a():
        from telethon import TelegramClient
        from telethon.sessions import MemorySession
        temp = TelegramClient(MemorySession(), int(api_id), str(api_hash))
        await temp.connect()
        await temp.send_code_request(phone)
        _login.clear()
        _login.update({"client": temp, "phone": phone, "api_id": int(api_id), "api_hash": str(api_hash)})
        return "code"

    try:
        return _call(_a(), 90)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def login_code(code: str) -> str:
    """Шаг 2: код из Telegram. Возвращает 'ok' | 'password'."""
    temp = _login.get("client")
    if temp is None:
        raise TgUserError("вход не начат — сначала /tglogin")

    async def _a():
        try:
            await temp.sign_in(_login["phone"], code=str(code).strip())
        except Exception as e:
            if type(e).__name__ == "SessionPasswordNeededError":
                return "password"
            raise
        await _finalize_login(temp)
        return "ok"

    try:
        return _call(_a(), 90)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def login_password(password: str) -> str:
    """Шаг 3 (2FA). Возвращает 'ok'."""
    temp = _login.get("client")
    if temp is None:
        raise TgUserError("вход не начат — сначала /tglogin")

    async def _a():
        await temp.sign_in(password=str(password))
        await _finalize_login(temp)
        return "ok"

    try:
        return _call(_a(), 90)
    except TgUserError:
        raise
    except Exception as e:
        raise TgUserError(_friendly(e))


def login_cancel() -> None:
    temp = _login.pop("client", None)
    if temp is not None:
        try:
            _call(temp.disconnect(), 10)
        except Exception:
            pass


async def _finalize_login(temp) -> None:
    global _ME_NAME
    try:
        me = await temp.get_me()
        _ME_NAME = str(getattr(me, "username", "") or "")
    except Exception:
        pass
    session_str = temp.session.save()
    save_credentials(_login["api_id"], _login["api_hash"], session_str)
    global _client
    with _client_lock:
        _client = temp
    _login.clear()
    logger.info("Telegram-сессия сохранена")
