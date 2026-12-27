"""📣 Рассылка покупателям: личные чаты Playerok, с лимитами и прогрессом.

Безопасность: только PM-чаты, максимум MAX_RECIPIENTS за запуск, пауза между
отправками, отправка только после явного подтверждения предпросмотром.
"""
from __future__ import annotations

import asyncio
import logging
import os

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from playerokapi.enums import ChatTypes

from .. import states
from .. import templates as templ
from ..helpful import get_playerok_bot, throw_float_message


router = Router()
logger = logging.getLogger("seal.telegram.broadcast")

SLEEP_BETWEEN = 2.0  # пауза между сообщениями, сек


async def _fetch_pm_chat_ids(limit: int) -> list[str]:
    """Уникальные ID личных чатов (не более limit), с пагинацией по 24."""
    plbot = get_playerok_bot()
    account = getattr(plbot, "account", None)
    if account is None:
        return []
    ids: list[str] = []
    cursor = None
    while len(ids) < limit:
        batch = min(24, limit - len(ids))
        page = await asyncio.to_thread(account.get_chats, batch, ChatTypes.PM)
        chats = list(getattr(page, "chats", []) or [])
        for chat in chats:
            cid = str(getattr(chat, "id", "") or "")
            if cid and cid not in ids:
                ids.append(cid)
        page_info = getattr(page, "page_info", None)
        cursor = getattr(page_info, "end_cursor", None) if page_info else None
        has_next = bool(getattr(page_info, "has_next_page", False)) if page_info else False
        if not chats or not has_next or not cursor:
            break
    return ids[:limit]


@router.callback_query(F.data == "broadcast_menu")
async def callback_broadcast_menu(callback: CallbackQuery, state: FSMContext):
    try:
        await state.clear()
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.broadcast_menu_text(),
            reply_markup=templ.broadcast_menu_kb(),
            callback=callback
        )
    except Exception:
        await callback.answer("❌ Не удалось открыть рассылку.", show_alert=True)


async def _pick_audience(callback: CallbackQuery, state: FSMContext, limit: int):
    await state.update_data(broadcast_limit=limit)
    await state.set_state(states.BroadcastStates.waiting_for_text)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.broadcast_prompt_text(templ.AUD_LABELS.get(limit, f"{limit} чатов")),
        reply_markup=templ.broadcast_cancel_kb(),
        callback=callback
    )


@router.callback_query(F.data == "broadcast_aud_20")
async def callback_broadcast_aud_20(callback: CallbackQuery, state: FSMContext):
    await _pick_audience(callback, state, 20)


@router.callback_query(F.data == "broadcast_aud_50")
async def callback_broadcast_aud_50(callback: CallbackQuery, state: FSMContext):
    await _pick_audience(callback, state, templ.MAX_RECIPIENTS)


def _cleanup_photo(data: dict) -> None:
    path = data.get("broadcast_photo")
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


@router.callback_query(F.data == "broadcast_cancel")
async def callback_broadcast_cancel(callback: CallbackQuery, state: FSMContext):
    _cleanup_photo(await state.get_data())
    await state.clear()
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.automations_text(),
        reply_markup=templ.automations_kb(),
        callback=callback
    )


@router.message(states.BroadcastStates.waiting_for_text, F.text)
async def handler_broadcast_text(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if len(raw) < templ.MIN_LEN or len(raw) > templ.MAX_LEN:
        await message.reply(
            f"❌ Длина текста — от {templ.MIN_LEN} до {templ.MAX_LEN} символов. Пришли ещё раз."
        )
        return
    await state.update_data(broadcast_photo=None)
    data = await state.get_data()
    limit = int(data.get("broadcast_limit") or 20)
    try:
        chat_ids = await _fetch_pm_chat_ids(limit)
    except Exception as e:
        logger.warning("Рассылка: не удалось получить чаты: %s", e)
        chat_ids = []
    if not chat_ids:
        await state.clear()
        await throw_float_message(
            state=state,
            message=message,
            text=templ.broadcast_empty_text(),
            reply_markup=templ.automations_kb(),
            send=True
        )
        return
    await state.update_data(broadcast_text=raw, broadcast_chat_ids=chat_ids)
    await state.set_state(None)
    await throw_float_message(
        state=state,
        message=message,
        text=templ.broadcast_preview_text(raw, templ.AUD_LABELS.get(limit, f"{limit} чатов"), len(chat_ids)),
        reply_markup=templ.broadcast_preview_kb(len(chat_ids)),
        send=True
    )


@router.message(states.BroadcastStates.waiting_for_text, F.photo)
async def handler_broadcast_photo(message: Message, state: FSMContext):
    """🖼 Фото (с подписью или без): подпись станет текстом рассылки."""
    caption = (message.caption or "").strip()
    if caption and (len(caption) < templ.MIN_LEN or len(caption) > templ.MAX_LEN):
        await message.reply(
            f"❌ Длина подписи — от {templ.MIN_LEN} до {templ.MAX_LEN} символов "
            f"(или убери подпись совсем). Пришли ещё раз."
        )
        return
    data = await state.get_data()
    limit = int(data.get("broadcast_limit") or 20)

    os.makedirs("bot_data", exist_ok=True)
    dest = os.path.join("bot_data", f"broadcast_{message.from_user.id}.jpg")
    try:
        await message.bot.download(message.photo[-1], destination=dest)
    except Exception as e:
        logger.warning("Рассылка: не удалось сохранить фото: %s", e)
        await message.reply("❌ Не удалось принять фото. Пришли ещё раз.")
        return

    try:
        chat_ids = await _fetch_pm_chat_ids(limit)
    except Exception as e:
        logger.warning("Рассылка: не удалось получить чаты: %s", e)
        chat_ids = []
    if not chat_ids:
        _cleanup_photo({"broadcast_photo": dest})
        await state.clear()
        await throw_float_message(
            state=state,
            message=message,
            text=templ.broadcast_empty_text(),
            reply_markup=templ.automations_kb(),
            send=True
        )
        return
    await state.update_data(broadcast_text=caption, broadcast_photo=dest, broadcast_chat_ids=chat_ids)
    await state.set_state(None)
    await throw_float_message(
        state=state,
        message=message,
        text=templ.broadcast_preview_text(caption, templ.AUD_LABELS.get(limit, f"{limit} чатов"), len(chat_ids), photo=True),
        reply_markup=templ.broadcast_preview_kb(len(chat_ids)),
        send=True
    )


@router.callback_query(F.data == "broadcast_confirm")
async def callback_broadcast_confirm(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    text = data.get("broadcast_text") or ""
    chat_ids = list(data.get("broadcast_chat_ids") or [])
    photo_path = data.get("broadcast_photo")
    if (not text and not photo_path) or not chat_ids:
        await callback.answer("Сессия рассылки устарела — начни заново.", show_alert=True)
        return
    plbot = get_playerok_bot()
    if plbot is None:
        await callback.answer("❌ Нет подключения к Playerok.", show_alert=True)
        return

    total = len(chat_ids)
    sent = failed = 0
    await state.set_state(None)
    await state.update_data(broadcast_text=None, broadcast_chat_ids=None)

    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.broadcast_progress_text(0, 0, total),
        reply_markup=None,
        callback=callback
    )
    for index, chat_id in enumerate(chat_ids, start=1):
        try:
            result = await asyncio.to_thread(
                plbot.send_message, chat_id, text or None,
                **({"images": [photo_path]} if photo_path else {})
            )
            if result is None:
                raise RuntimeError("нет подключения к Playerok")
            sent += 1
        except Exception as e:
            failed += 1
            logger.warning("Рассылка: не удалось отправить в чат %s: %s", chat_id, e)
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.broadcast_progress_text(sent, failed, total),
            reply_markup=None
        )
        if index < total:
            await asyncio.sleep(SLEEP_BETWEEN)

    _cleanup_photo({"broadcast_photo": photo_path})
    logger.info("Рассылка завершена: отправлено %s, ошибок %s", sent, failed)
    await throw_float_message(
        state=state,
        message=callback.message,
        text=templ.broadcast_done_text(sent, failed),
        reply_markup=templ.automations_kb()
    )
