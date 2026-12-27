import html
import random
from logging import getLogger

from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, Message, CallbackQuery, FSInputFile, InputMediaPhoto
from aiogram.exceptions import TelegramAPIError

from . import templates as templ

logger = getLogger("tgbot.helpful")


_RANDOM_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 Edg/140.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
)


def random_user_agent(exclude: str | None = None) -> str:
    """Случайный User-Agent настоящего браузера. `exclude` — не выдавать это же значение
    (чтобы «Сгенерировать случайный» не предлагал текущий)."""
    choices = [ua for ua in _RANDOM_USER_AGENTS if ua != (exclude or "").strip()] or list(_RANDOM_USER_AGENTS)
    return random.choice(choices)


def user_agent_error(user_agent: str) -> str | None:
    """Проверяет User-Agent перед сохранением. Возвращает текст ошибки или None.

    Настоящий User-Agent состоит только из видимых ASCII-символов
    («Mozilla/5.0 (Windows NT 10.0; ...) Chrome/140...»). Кириллица, эмодзи и
    прочие не-ASCII символы ломают HTTP-заголовок, поэтому такое значение не принимаем.
    """
    value = str(user_agent or "").strip()
    if len(value) < 10:
        return "❌ Слишком короткое значение. Скопируйте User-Agent браузера целиком."
    if len(value) > 512:
        return "❌ Слишком длинное значение (больше 512 символов)."
    bad = sorted({ch for ch in value if not (" " <= ch <= "~")})
    if bad:
        shown = " ".join(repr(ch)[1:-1] for ch in bad[:10])
        return (
            "❌ В User-Agent есть недопустимые символы (кириллица, эмодзи и т.п.): "
            f"<code>{html.escape(shown)}</code>\n"
            "User-Agent должен состоять только из латиницы, цифр и знаков. "
            "Скопируйте его из браузера целиком."
        )
    return None


def get_playerok_bot():
    """Получает экземпляр Playerok бота"""
    from plbot.playerokbot import get_playerok_bot as _get_playerok_bot
    return _get_playerok_bot()


async def do_auth(message: Message, state: FSMContext) -> Message | None:
    """
    Начинает процесс авторизации в боте (запрашивает пароль, указанный в конфиге).

    :param message: Исходное сообщение.
    :type message: `aiogram.types.Message`

    :param state: Исходное состояние.
    :type state: `aiogram.fsm.context.FSMContext`
    """
    from . import states
    
    await state.set_state(states.SystemStates.waiting_for_password)
    return await throw_float_message(
        state=state,
        message=message,
        text=templ.sign_text('🔑 Введите ключ-пароль, указанный вами в конфиге бота ↓'),
        reply_markup=templ.destroy_kb()
    )


_PHOTO_CAPTION_LIMIT = 1000


def _photo_caption(text: str) -> str:
    """Подпись к фото ограничена 1024 символами."""
    if len(text) <= _PHOTO_CAPTION_LIMIT:
        return text
    return text[:_PHOTO_CAPTION_LIMIT - 3] + "…"


def _kb_has_icons(kb) -> bool:
    try:
        return any(
            getattr(btn, "icon_custom_emoji_id", None)
            for row in kb.inline_keyboard
            for btn in row
        )
    except Exception:
        return False


def _strip_kb_icons(kb):
    """Пересобирает клавиатуру без icon_custom_emoji_id."""
    from aiogram.types import InlineKeyboardMarkup

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(**{
                k: v for k, v in btn.model_dump(exclude_none=True).items()
                if k != "icon_custom_emoji_id"
            })
            for btn in row
        ]
        for row in kb.inline_keyboard
    ])


async def _entity_safe(sender, plain_text: str, reply_markup=None):
    """Отправка с авто-fallback: если Telegram не принял премиум-эмодзи
    (в тексте или на кнопках), отключаем их и шлём повторно без них."""
    try:
        # sender — лямбда (t, kb): первый вызов тоже передаёт ОБА аргумента,
        # иначе TypeError «missing 1 required positional argument: kb».
        return await sender(plain_text, reply_markup)
    except TelegramAPIError as e:
        emsg = str(getattr(e, "message", "") or "").lower()
        emoji_issue = "entity" in emsg or "emoji" in emsg or "can't parse" in emsg
        if not emoji_issue:
            raise
        changed = False
        if templ.pe_enabled():
            templ.pe_disable()
            plain_text = templ.pe_strip(plain_text)
            changed = True
        if reply_markup is not None and _kb_has_icons(reply_markup):
            reply_markup = _strip_kb_icons(reply_markup)
            changed = True
        if changed:
            return await sender(plain_text, reply_markup)
        raise


async def throw_float_message(state: FSMContext, message: Message, text: str, 
                              reply_markup: InlineKeyboardMarkup = None,
                              callback: CallbackQuery = None,
                              send: bool = False,
                              delete_user_message: bool = True) -> Message | None:
    """
    Изменяет плавающее сообщение (изменяет текст акцентированного сообщения) или родительское сообщение бота, переданное в аргумент `message`.\n
    Если не удалось найти акцентированное сообщение, или это сообщение - команда, отправит новое акцентированное сообщение.

    :param state: Состояние бота.
    :type state: `aiogram.fsm.context.FSMContext`
    
    :param message: Переданный в handler объект сообщения.
    :type message: `aiogram.types.Message`

    :param text: Текст сообщения.
    :type text: `str`

    :param reply_markup: Клавиатура сообщения, _опционально_.
    :type reply_markup: `aiogram.typesInlineKeyboardMarkup.`

    :param callback: CallbackQuery хендлера, для ответа пустой AnswerCallbackQuery, _опционально_.
    :type callback: `aiogram.types.CallbackQuery` or `None`

    :param send: Отправить ли новое акцентированное сообщение, _опционально_.
    :type send: `bool`
    """
    from .telegrambot import get_telegram_bot
    bot = None
    mess = None
    accent_message_id = None
    target_chat_id = None
    was_photo = False
    result_is_photo = False
    try:
        tg_bot = get_telegram_bot()
        if tg_bot is None:
            return None
        bot = tg_bot.bot

        if message is None and callback is not None:
            message = callback.message
        if message is None:
            return None

        data = await state.get_data()
        message_chat = getattr(message, "chat", None)
        target_chat_id = getattr(message_chat, "id", None)
        if target_chat_id is None and callback and callback.from_user:
            target_chat_id = callback.from_user.id

        current_message_id = getattr(message, "message_id", None)
        message_from_user_id = getattr(getattr(message, "from_user", None), "id", None)

        accent_message_id = current_message_id
        if message_from_user_id is not None and message_from_user_id != bot.id:
            accent_message_id = data.get("accent_message_id")
        new_mess_cond = False

        # Экран может нести таблицу-карточку (RichText.image → путь PNG):
        # тогда сообщение показывается как фото с подписью.
        image = getattr(text, "image", None)
        text_str = str(text)
        was_photo = bool(data.get("accent_is_photo")) or bool(getattr(message, "photo", None))

        async def _delete_user_command():
            if (
                message_from_user_id is not None
                and message_from_user_id != bot.id
                and delete_user_message
                and target_chat_id is not None
                and current_message_id is not None
            ):
                await bot.delete_message(target_chat_id, current_message_id)

        # ── Нативный Rich Message (Bot API 10.1): таблицу рисует Telegram ──
        rich_done = False
        rich_html = getattr(text, "rich_html", None)
        message_text_early = getattr(message, "text", None)
        new_mess_cond = bool(
            message_from_user_id is not None
            and message_from_user_id != bot.id
            and message_text_early is not None
            and message_text_early.startswith("/")
        )
        if rich_html and target_chat_id is not None:
            try:
                from aiogram.types import InputRichMessage
                rm = InputRichMessage(html=rich_html)
                if accent_message_id is not None and not new_mess_cond and not send and not was_photo:
                    await _delete_user_command()
                    mess = await bot.edit_message_text(
                        chat_id=target_chat_id,
                        message_id=accent_message_id,
                        text=text_str,
                        rich_message=rm,
                        reply_markup=reply_markup,
                    )
                else:
                    if accent_message_id is not None:
                        try:
                            await bot.delete_message(target_chat_id, accent_message_id)
                        except Exception:
                            pass
                        accent_message_id = None
                    await _delete_user_command()
                    mess = await bot.send_rich_message(
                        chat_id=target_chat_id,
                        rich_message=rm,
                        reply_markup=reply_markup,
                    )
                rich_done = mess is not None
            except Exception as e:
                logger.warning("Rich Message не удался (%r) — откат на обычный рендер", e)
                rich_done = False

        if rich_done:
            pass
        elif image is not None:
            # ── Таблица → фото-сообщение ──
            if accent_message_id is not None and not new_mess_cond and not send:
                if was_photo:
                    try:
                        await _delete_user_command()
                        mess = await _entity_safe(
                            lambda t, kb: bot.edit_message_media(
                                chat_id=target_chat_id,
                                message_id=accent_message_id,
                                media=InputMediaPhoto(
                                    media=FSInputFile(image),
                                    caption=_photo_caption(t),
                                    parse_mode="HTML",
                                ),
                                reply_markup=kb,
                            ),
                            text_str,
                            reply_markup,
                        )
                    except TelegramAPIError as e:
                        emsg = (e.message or "").lower()
                        if "message to edit not found" in emsg or "media not found" in emsg:
                            accent_message_id = None
                        elif "message is not modified" in emsg:
                            pass
                        elif "query is too old" in emsg:
                            return
                        else:
                            raise
                else:
                    try:
                        await bot.delete_message(target_chat_id, accent_message_id)
                    except Exception:
                        pass
                    accent_message_id = None
            if (accent_message_id is None or new_mess_cond or send) and mess is None and target_chat_id is not None:
                mess = await _entity_safe(
                    lambda t, kb: bot.send_photo(
                        chat_id=target_chat_id,
                        photo=FSInputFile(image),
                        caption=_photo_caption(t),
                        parse_mode="HTML",
                        reply_markup=kb,
                    ),
                    text_str,
                    reply_markup,
                )
            result_is_photo = True
        elif not send:
            # ── Обычный текст ──
            message_text = getattr(message, "text", None)
            if message_text is not None:
                new_mess_cond = (
                    message_from_user_id is not None
                    and message_from_user_id != bot.id
                    and message_text.startswith('/')
                )

            if accent_message_id is not None and was_photo and not new_mess_cond:
                # акцент был фото-сообщением, новый экран — без таблицы:
                # фото нельзя превратить в текст, шлём заново
                try:
                    await bot.delete_message(target_chat_id, accent_message_id)
                except Exception:
                    pass
                accent_message_id = None

            if accent_message_id is not None and not new_mess_cond:
                try:
                    await _delete_user_command()
                    mess = await _entity_safe(
                        lambda t, kb: bot.edit_message_text(
                            text=t,
                            reply_markup=kb,
                            chat_id=target_chat_id,
                            message_id=accent_message_id,
                            parse_mode="HTML",
                        ),
                        text_str,
                        reply_markup,
                    )
                except TelegramAPIError as e:
                    if "message to edit not found" in e.message.lower():
                        accent_message_id = None
                    elif "message is not modified" in e.message.lower():
                        pass
                    elif "query is too old" in e.message.lower():
                        return
                    else:
                        raise e

            if (accent_message_id is None or new_mess_cond or send) and mess is None and target_chat_id is not None:
                mess = await _entity_safe(
                    lambda t, kb: bot.send_message(
                        chat_id=target_chat_id,
                        text=t,
                        reply_markup=kb,
                        parse_mode="HTML",
                    ),
                    text_str,
                    reply_markup,
                )
        if callback:
            await bot.answer_callback_query(
                callback_query_id=callback.id,
                show_alert=False,
                cache_time=0
            )
    except Exception as e:
        try:
            if bot is not None and accent_message_id is not None and target_chat_id is not None:
                if result_is_photo or was_photo:
                    # фото нельзя отредактировать текстом ошибки — заменяем
                    try:
                        await bot.delete_message(target_chat_id, accent_message_id)
                    except Exception:
                        pass
                    mess = await bot.send_message(
                        chat_id=target_chat_id,
                        reply_markup=templ.destroy_kb(),
                        text=templ.error_text(e),
                        parse_mode="HTML"
                    )
                else:
                    mess = await bot.edit_message_text(
                        chat_id=target_chat_id,
                        reply_markup=templ.destroy_kb(),
                        text=templ.error_text(e),
                        message_id=accent_message_id,
                        parse_mode="HTML"
                    )
            elif bot is not None and target_chat_id is not None:
                mess = await bot.send_message(
                    chat_id=target_chat_id,
                    reply_markup=templ.destroy_kb(),
                    text=templ.error_text(e),
                    parse_mode="HTML"
                )
        except Exception as e:
            if bot is not None and target_chat_id is not None:
                mess = await bot.send_message(
                    chat_id=target_chat_id,
                    reply_markup=templ.destroy_kb(),
                    text=templ.error_text(e),
                    parse_mode="HTML"
                )
    finally:
        if mess:
            await state.update_data(
                accent_message_id=mess.message_id,
                accent_is_photo=result_is_photo,
            )
    return mess
