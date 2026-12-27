import asyncio

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext

from .. import templates as templ
from .. import callback_datas as calls
from ..helpful import throw_float_message

router = Router()

@router.callback_query(calls.MenuNavigation.filter())
async def callback_menu_navigation(callback: CallbackQuery, callback_data: calls.MenuNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        if to in ["default", "main"]:
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.menu_text(),
                reply_markup=templ.menu_kb(page=0),
                callback=callback
            )
        else:
            await callback.answer("❌ Неизвестный раздел меню.", show_alert=True)
            
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при загрузке меню.", show_alert=True)

@router.callback_query(calls.MenuPagination.filter())
async def callback_menu_pagination(callback: CallbackQuery, callback_data: calls.MenuPagination, state: FSMContext):
    try:
        await state.set_state(None)
        page = callback_data.page
        
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.menu_text(),
            reply_markup=templ.menu_kb(page=page),
            callback=callback
        )
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при переключении страницы.", show_alert=True)

@router.callback_query(calls.InstructionNavigation.filter())
async def callback_instruction_navigation(callback: CallbackQuery, callback_data: calls.InstructionNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        if to in ["default", "main"]:
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.instruction_text(),
                reply_markup=templ.instruction_kb(),
                callback=callback
            )
        elif to == "commands":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.instruction_comms_text(),
                reply_markup=templ.instruction_comms_kb(),
                callback=callback
            )
        else:
            await callback.answer("❌ Неизвестный раздел инструкций.", show_alert=True)
            
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при загрузке инструкций.", show_alert=True)

@router.callback_query(calls.SettingsNavigation.filter())
async def callback_settings_navigation(callback: CallbackQuery, callback_data: calls.SettingsNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        # Сохраняем текущее меню в state для правильного возврата после переключения
        await state.update_data(from_menu=to)
        
        if to in ["default", "main"]:
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.settings_text(),
                reply_markup=templ.settings_kb(),
                callback=callback
            )
        elif to == "raise":
            try:
                text = templ.settings_raise_text()
                kb = templ.settings_raise_kb()
                await throw_float_message(
                    state=state,
                    message=callback.message,
                    text=text,
                    reply_markup=kb,
                    callback=callback
                )
            except Exception as e:
                import traceback
                from logging import getLogger
                getLogger("tgbot").error(f"Ошибка при загрузке настроек автоподнятия: {e}", exc_info=True)
                await callback.answer(f"❌ Ошибка: {str(e)}", show_alert=True)
        else:
            text_func = getattr(templ, f'settings_{to}_text', None)
            kb_func = getattr(templ, f'settings_{to}_kb', None)
            
            if text_func and kb_func:
                try:
                    text = text_func()
                    kb = kb_func()
                    
                    if not isinstance(text, str):
                        text = ""
                        
                    if not isinstance(kb, InlineKeyboardMarkup):
                        kb = None
                    
                    await throw_float_message(
                        state=state,
                        message=callback.message,
                        text=text,
                        reply_markup=kb,
                        callback=callback
                    )
                    
                except Exception as e:
                    await callback.answer("❌ Ошибка при загрузке раздела настроек.", show_alert=True)
            else:
                await callback.answer("❌ Этот раздел настроек временно недоступен.", show_alert=True)
                
    except Exception as e:
        await callback.answer("❌ Произошла критическая ошибка при загрузке настроек.", show_alert=True)


@router.callback_query(calls.ProfileNavigation.filter())
async def callback_profile_navigation(callback: CallbackQuery, callback_data: calls.ProfileNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        if to in ["default", "main"]:
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.profile_text(),
                reply_markup=templ.profile_kb(),
                callback=callback
            )
        else:
            await callback.answer("❌ Неизвестный раздел профиля.", show_alert=True)
            
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при загрузке профиля.", show_alert=True)


@router.callback_query(calls.AutomationHub.filter())
async def callback_automation_hub(callback: CallbackQuery, callback_data: calls.AutomationHub, state: FSMContext):
    """🤖 Автоматизации: все автопилоты в одном подменю."""
    try:
        await state.set_state(None)
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.automations_text(),
            reply_markup=templ.automations_kb(),
            callback=callback
        )
    except Exception:
        await callback.answer("❌ Не удалось открыть раздел.", show_alert=True)


@router.callback_query(calls.SettingsHub.filter())
async def callback_settings_hub(callback: CallbackQuery, callback_data: calls.SettingsHub, state: FSMContext):
    """⚙️ Настройки: служебные разделы в одном подменю."""
    try:
        await state.set_state(None)
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.settings_hub_text(),
            reply_markup=templ.settings_hub_kb(),
            callback=callback
        )
    except Exception:
        await callback.answer("❌ Не удалось открыть раздел.", show_alert=True)


@router.callback_query(calls.QuickSection.filter())
async def callback_quick_section(callback: CallbackQuery, callback_data: calls.QuickSection, state: FSMContext):
    """Быстрый переход в Сделки/Чаты/Товары прямо из главного меню."""
    try:
        await state.set_state(None)
        section = callback_data.section

        if section == "deals":
            from .deals import show_deals_menu
            await show_deals_menu(message=callback.message, state=state, callback=callback, force_reload=True)
        elif section == "chats":
            from .chats import show_chats_menu
            await show_chats_menu(message=callback.message, state=state, callback=callback, force_reload=True)
        elif section == "items":
            from .items import show_items_menu
            await show_items_menu(callback.message, state, callback=callback)
        else:
            await callback.answer("❌ Неизвестный раздел.", show_alert=True)

    except Exception as e:
        await callback.answer("❌ Не удалось открыть раздел. Попробуйте кнопку внизу клавиатуры.", show_alert=True)


@router.callback_query(F.data == "toggle_evening_digest")
async def callback_toggle_evening_digest(callback: CallbackQuery, state: FSMContext):
    """🌙 Вечерняя сводка: вкл/выкл (кнопка на экране статистики)."""
    try:
        from settings import Settings as sett

        config = sett.get("config")
        bot_cfg = config.setdefault("telegram", {}).setdefault("bot", {})
        bot_cfg["evening_digest_enabled"] = not bool(bot_cfg.get("evening_digest_enabled", True))
        sett.set("config", config)
        await callback.answer("🌙 Сводка включена" if bot_cfg["evening_digest_enabled"] else "🌙 Сводка выключена")
        await callback_stats_navigation(callback, calls.StatsNavigation(to="main"), state)
    except Exception:
        await callback.answer("❌ Не удалось изменить настройку.", show_alert=True)


@router.callback_query(F.data == "set_month_goal")
async def callback_set_month_goal(callback: CallbackQuery, state: FSMContext):
    """🎯 Ввод цели месяца."""
    try:
        from ..states import MonthGoalStates

        await state.set_state(MonthGoalStates.waiting_for_value)
        await throw_float_message(
            state=state,
            message=callback.message,
            text="🎯 <b>Цель месяца</b>\n\n"
                 "Введите сумму выручки, которую хотите сделать за месяц, одним числом.\n"
                 "Пример: <code>50000</code>\n\n"
                 "Прогресс будет виден в «📊 Статистика».",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Отмена", callback_data="clear_month_goal_input")],
                [InlineKeyboardButton(text="⬅️ Назад", callback_data=calls.StatsNavigation(to="main").pack())],
            ]),
            callback=callback,
        )
    except Exception:
        await callback.answer("❌ Не удалось открыть ввод цели.", show_alert=True)


@router.callback_query(F.data == "clear_month_goal")
async def callback_clear_month_goal(callback: CallbackQuery, state: FSMContext):
    """🎯 Убрать цель месяца (0 = выключена)."""
    try:
        from settings import Settings as sett

        config = sett.get("config")
        config.setdefault("playerok", {})["month_goal"] = 0.0
        sett.set("config", config)
        await callback.answer("🎯 Цель убрана")
        await callback_stats_navigation(callback, calls.StatsNavigation(to="main"), state)
    except Exception:
        await callback.answer("❌ Не удалось убрать цель.", show_alert=True)


@router.callback_query(F.data == "clear_month_goal_input")
async def callback_clear_month_goal_input(callback: CallbackQuery, state: FSMContext):
    """Отмена ввода цели."""
    await state.set_state(None)
    await callback_stats_navigation(callback, calls.StatsNavigation(to="main"), state)


@router.callback_query(calls.StatsNavigation.filter())
async def callback_stats_navigation(callback: CallbackQuery, callback_data: calls.StatsNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        if to in ["default", "main", "all", "month", "week", "calweek"]:
            period = to if to in ("month", "week", "calweek") else "all"
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.stats_text(period=period),
                reply_markup=templ.stats_kb(period=period),
                callback=callback
            )
        else:
            await callback.answer("❌ Неизвестный раздел статистики.", show_alert=True)
            
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при загрузке статистики.", show_alert=True)


@router.callback_query(calls.StatsChart.filter())
async def callback_stats_chart(callback: CallbackQuery, callback_data: calls.StatsChart, state: FSMContext):
    try:
        await state.set_state(None)
        period = callback_data.period if callback_data.period in ("week", "calweek", "month") else "week"
        metric = callback_data.metric if callback_data.metric in ("sales_sum", "sales_count", "refund_count", "raises_sum") else "sales_sum"
        await throw_float_message(
            state=state,
            message=callback.message,
            text=templ.stats_chart_text(period=period, metric=metric),
            reply_markup=templ.stats_chart_kb(period=period, metric=metric),
            callback=callback
        )
    except Exception as e:
        await callback.answer("❌ Не удалось построить график.", show_alert=True)


@router.callback_query(calls.MessagesNavigation.filter())
async def callback_messages_navigation(callback: CallbackQuery, callback_data: calls.MessagesNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        if to in ["default", "main"]:
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_text(),
                reply_markup=templ.messages_kb(),
                callback=callback
            )
        elif to == "greeting":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_greeting_text(),
                reply_markup=templ.messages_greeting_kb(),
                callback=callback
            )
        elif to == "confirmation_seller":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_confirmation_seller_text(),
                reply_markup=templ.messages_confirmation_seller_kb(),
                callback=callback
            )
        elif to == "confirmation_buyer":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_confirmation_buyer_text(),
                reply_markup=templ.messages_confirmation_buyer_kb(),
                callback=callback
            )
        elif to == "deal_has_problem":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_deal_has_problem_text(),
                reply_markup=templ.messages_deal_has_problem_kb(),
                callback=callback
            )
        elif to == "deal_problem_resolved":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_deal_problem_resolved_text(),
                reply_markup=templ.messages_deal_problem_resolved_kb(),
                callback=callback
            )
        elif to == "review":
            await throw_float_message(
                state=state,
                message=callback.message,
                text=templ.messages_review_text(),
                reply_markup=templ.messages_review_kb(),
                callback=callback
            )
        else:
            await callback.answer("❌ Неизвестный раздел автоответов.", show_alert=True)
            
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при загрузке раздела автоответов.", show_alert=True)


@router.callback_query(calls.LogsNavigation.filter())
async def callback_logs_navigation(callback: CallbackQuery, callback_data: calls.LogsNavigation, state: FSMContext):
    try:
        await state.set_state(None)
        to = callback_data.to
        
        if to in ["default", "main"]:
            from ..handlers.log_commands import get_latest_logs, get_latest_log_file, _safe_edit_text

            msg = await callback.message.answer("⏳ Загружаю логи...")
            log_text = await asyncio.get_event_loop().run_in_executor(None, get_latest_logs)

            kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Обновить", callback_data=calls.LogsAction(action="refresh").pack())],
                [InlineKeyboardButton(text="❌ Закрыть", callback_data=calls.LogsAction(action="close").pack())]
            ])
            await _safe_edit_text(msg, log_text, reply_markup=kb)

            latest_log = get_latest_log_file()
            if latest_log is not None and latest_log.exists():
                await callback.message.answer_document(
                    FSInputFile(str(latest_log)),
                    caption=f"📎 Файл лога: {latest_log.name}"
                )
            await callback.answer()
        else:
            await callback.answer("❌ Неизвестный раздел логов.", show_alert=True)
            
    except Exception as e:
        await callback.answer("❌ Произошла ошибка при загрузке логов.", show_alert=True)


