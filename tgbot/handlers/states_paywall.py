# -*- coding: utf-8 -*-
"""💎 Paywall: оплата криптой, ввод кода активации."""
from aiogram import F, Router, types
from aiogram.fsm.context import FSMContext

from settings import Settings as sett

from .. import states
from .. import templates as templ
from .. import callback_datas as calls
from ..helpful import throw_float_message

router = Router()


@router.callback_query(F.data == "paywall")
async def callback_paywall(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await throw_float_message(
        state=state, message=callback.message,
        text=templ.paywall_text(), reply_markup=templ.paywall_kb(),
        callback=callback,
    )


@router.callback_query(F.data == "pay_crypto")
async def callback_pay_crypto(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await throw_float_message(
        state=state, message=callback.message,
        text=templ.pay_crypto_text(), reply_markup=templ.pay_crypto_kb(),
        callback=callback,
    )


@router.callback_query(F.data == "pay_enter_code")
async def callback_pay_enter_code(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(states.PaywallStates.waiting_for_code)
    await throw_float_message(
        state=state, message=callback.message,
        text="🔑 <b>Активация Premium</b>\n\n"
             "Отправьте код одним сообщением.\n"
             "Пример: <code>PILOT-030-1A2B3C4D</code>",
        reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(text="❌ Отмена", callback_data="paywall")],
        ]),
        callback=callback,
    )


@router.message(states.PaywallStates.waiting_for_code, F.text)
async def handler_pay_code(message: types.Message, state: FSMContext):
    from core.license import apply_code

    ok, msg = apply_code(message.text or "")
    await state.set_state(None)
    if ok:
        await throw_float_message(
            state=state, message=message, text=msg,
            reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[
                [types.InlineKeyboardButton(text="🏠 В меню", callback_data=calls.MenuNavigation(to="main").pack())],
            ]),
        )
    else:
        await throw_float_message(
            state=state, message=message, text=msg,
            reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[
                [types.InlineKeyboardButton(text="🔑 Попробовать ещё раз", callback_data="pay_enter_code")],
                [types.InlineKeyboardButton(text="⬅️ Отмена", callback_data="paywall")],
            ]),
        )
