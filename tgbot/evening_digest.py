# -*- coding: utf-8 -*-
"""🌙 Вечерняя сводка: каждый день в 21:00 бот присылает итоги дня карточкой.

Включается/выключается кнопкой в «📊 Статистика»
(config → telegram.bot.evening_digest_enabled, по умолчанию включена).
"""
import asyncio
import logging
from datetime import date, datetime, timedelta

logger = logging.getLogger("seal")

DIGEST_HOUR = 21  # локальное время отправки


def _fmt(value) -> str:
    """Компактная сумма: без хвостовых нулей, с пробелами между разрядами."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0
    s = f"{value:,.2f}".replace(",", " ").replace(".00", "")
    return s


def digest_rows(summary: dict) -> list:
    """Пары «параметр — значение» для карточки сводки (чистая функция, тестируется)."""
    profit = (
        float(summary.get("sales_sum", 0.0))
        - float(summary.get("refund_sum", 0.0))
        - float(summary.get("raises_sum", 0.0))
    )
    top = summary.get("top_item") or {}
    top_name = str(top.get("name") or "—")
    top_count = top.get("count")
    top_line = top_name if not top_count else f"{top_name} ({top_count} шт.)"
    return [
        ("📦 Продажи", str(int(summary.get("sales_count", 0)))),
        ("💰 Выручка", f"{_fmt(summary.get('sales_sum'))}₽"),
        ("🔄 Возвраты", f"{int(summary.get('refund_count', 0))} · {_fmt(summary.get('refund_sum'))}₽"),
        ("📈 Поднятия", f"{_fmt(summary.get('raises_sum'))}₽"),
        ("🎯 Итог до комиссий и себестоимости", f"{_fmt(profit)}₽"),
        ("⭐ Отзывы", str(int(summary.get("reviews_count", 0)))),
        ("🔥 Лучший товар", top_line),
    ]


def _seconds_until_digest(now: datetime | None = None) -> float:
    """Сколько секунд ждать до ближайшей отправки (чистая функция, тестируется)."""
    now = now or datetime.now()
    target = now.replace(hour=DIGEST_HOUR, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def _send_digest(bot, chat_id, period: str = None) -> bool:
    """Формирует и отправляет сводку за сегодня в указанный чат."""
    try:
        from plbot.stats import summarize_days

        summary = summarize_days([date.today().isoformat()])
        from .templates.table_render import render_cards, kv_card

        rows = digest_rows(summary)
        caption = (
            f"🌙 <b>Вечерняя сводка</b> · {date.today().strftime('%d.%m.%Y')}\n\n"
            "Итоги дня по данным бота. Подробности — в «📊 Статистика»."
        )
        image = render_cards([kv_card("🌙", "Итоги дня", rows)])
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

        from . import callback_datas as calls

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Открыть статистику",
                                  callback_data=calls.StatsNavigation(to="main").pack())],
        ])
        if image:
            from aiogram.types import FSInputFile

            await bot.send_photo(
                chat_id=chat_id,
                photo=FSInputFile(image),
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
            )
        else:
            text = caption + "\n\n" + "\n".join(f"{a}: {b}" for a, b in rows)
            await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML", reply_markup=kb)
        return True
    except Exception as e:
        logger.warning(f"Вечерняя сводка не отправлена в чат {chat_id}: {e}")
        return False


async def digest_loop(bot):
    """Фоновый цикл: раз в сутки в 21:00 шлёт сводку всем подписчикам."""
    logger.info("🌙 Цикл вечерней сводки запущен (время: %02d:00)", DIGEST_HOUR)
    while True:
        try:
            await asyncio.sleep(_seconds_until_digest())
            try:
                from settings import Settings as sett

                config = sett.get("config")
                enabled = bool(config.get("telegram", {}).get("bot", {}).get("evening_digest_enabled", True))
                users = config.get("telegram", {}).get("bot", {}).get("signed_users", []) or []
            except Exception as e:
                logger.warning(f"Не удалось прочитать конфиг для вечерней сводки: {e}")
                continue
            if not enabled:
                continue
            for chat_id in users:
                try:
                    await _send_digest(bot, chat_id)
                except Exception as e:
                    logger.warning(f"Сводка для {chat_id}: {e}")
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            logger.info("🌙 Цикл вечерней сводки остановлен")
            raise
        except Exception as e:
            logger.warning(f"Ошибка цикла вечерней сводки: {e}; перезапуск через 10 минут")
            await asyncio.sleep(600)


def start_digest_loop(telegram_bot) -> None:
    """Регистрирует фоновую задачу (вызывается из TelegramBot.run_bot)."""
    try:
        asyncio.get_running_loop().create_task(digest_loop(telegram_bot.bot))
    except Exception as e:
        logger.warning(f"Не удалось запустить вечернюю сводку: {e}")
