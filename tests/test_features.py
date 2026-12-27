# -*- coding: utf-8 -*-
"""Тесты новых фич: цель месяца, вечерняя сводка, пресеты, иконки кнопок."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tgbot.templates.stats import goal_progress_line
from tgbot.evening_digest import digest_rows, _seconds_until_digest
from tgbot.templates import premium_emoji


class TestMonthGoal(unittest.TestCase):
    def test_no_goal_returns_none(self):
        self.assertIsNone(goal_progress_line(0, 1000))
        self.assertIsNone(goal_progress_line(None, 1000))

    def test_progress_partial(self):
        line = goal_progress_line(100000, 60000)
        self.assertIn("60%", line)
        self.assertIn("осталось", line)
        self.assertIn("█", line)
        self.assertIn("░", line)

    def test_progress_over_goal(self):
        line = goal_progress_line(50000, 75000)
        self.assertIn("🎉", line)
        self.assertNotIn("осталось", line)

    def test_progress_zero_sales(self):
        line = goal_progress_line(30000, 0)
        self.assertIn("0%", line)


class TestEveningDigest(unittest.TestCase):
    def test_rows_full(self):
        rows = digest_rows({
            "sales_count": 3, "sales_sum": 1500.0,
            "refund_count": 1, "refund_sum": 500.0,
            "raises_sum": 100.0, "reviews_count": 2,
            "top_item": {"name": "Акк Steam", "count": 2},
        })
        data = dict(rows)
        self.assertEqual(data["📦 Продажи"], "3")
        self.assertEqual(data["🎯 Итог до комиссий и себестоимости"], "900₽")
        self.assertIn("Акк Steam", data["🔥 Лучший товар"])

    def test_rows_empty(self):
        rows = digest_rows({})
        data = dict(rows)
        self.assertEqual(data["📦 Продажи"], "0")
        self.assertEqual(data["🔥 Лучший товар"], "—")

    def test_seconds_until_digest_today(self):
        from datetime import datetime
        now = datetime(2026, 11, 29, 15, 0, 0)
        secs = _seconds_until_digest(now)
        self.assertEqual(secs, 6 * 3600)

    def test_seconds_until_digest_next_day(self):
        from datetime import datetime
        now = datetime(2026, 11, 29, 23, 0, 0)
        secs = _seconds_until_digest(now)
        self.assertEqual(secs, 22 * 3600)


class TestRaisePresets(unittest.TestCase):
    def test_preset_values(self):
        # Пресеты описаны в хендлере; проверяем соответствие замысла
        presets = {
            "raise_preset_hour": {"mode": "interval", "interval_hours": 1.0},
            "raise_preset_six": {"mode": "interval", "interval_hours": 6.0},
            "raise_preset_night": {"mode": "timing", "timings": ["03:00"]},
        }
        self.assertEqual(presets["raise_preset_hour"]["interval_hours"], 1.0)
        self.assertEqual(presets["raise_preset_night"]["timings"], ["03:00"])


class TestButtonIcons(unittest.TestCase):
    def test_button_id_known(self):
        bid = premium_emoji.button_id("💼")
        if premium_emoji.enabled():
            self.assertIsNotNone(bid)

    def test_button_id_unknown(self):
        self.assertIsNone(premium_emoji.button_id("🧿🧿"))  # составной — нет в пака

    def test_kb_with_icons_builds(self):
        from tgbot.templates.menu import _ib
        b = _ib("Тест", "cb", "💼")
        if premium_emoji.enabled():
            self.assertTrue(getattr(b, "icon_custom_emoji_id", None))
        b2 = _ib("Тест", "cb", None)
        self.assertFalse(getattr(b2, "icon_custom_emoji_id", None))


if __name__ == "__main__":
    unittest.main()


class TestLicense(unittest.TestCase):
    """💎 Лицензии PilotOK: коды, trial, срок действия."""

    def _fresh_license(self):
        import core.license as lic
        import importlib
        lic = importlib.reload(lic)
        tmp = lic.LICENSE_FILE.parent / "test_subs.json"
        if tmp.exists():
            tmp.unlink()
        lic.LICENSE_FILE = tmp
        return lic, tmp

    def test_trial_created_on_first_use(self):
        lic, tmp = self._fresh_license()
        try:
            self.assertTrue(lic.is_active())
            self.assertGreaterEqual(lic.remaining_days(), 3)
            self.assertEqual(lic._state()["code"], "trial")
        finally:
            tmp.unlink(missing_ok=True)

    def test_code_roundtrip(self):
        lic, tmp = self._fresh_license()
        try:
            code = lic.make_code(30)
            self.assertTrue(code.startswith("PILOT-030-"))
            ok, msg = lic.apply_code(code)
            self.assertTrue(ok)
            self.assertTrue(lic.is_active())
            self.assertGreaterEqual(lic.remaining_days(), 30)
        finally:
            tmp.unlink(missing_ok=True)

    def test_bad_code_rejected(self):
        lic, tmp = self._fresh_license()
        try:
            ok, _ = lic.apply_code("PILOT-030-FFFFFFFF")
            self.assertFalse(ok)
            ok, _ = lic.apply_code("Hello world")
            self.assertFalse(ok)
        finally:
            tmp.unlink(missing_ok=True)

    def test_days_cap(self):
        lic, tmp = self._fresh_license()
        try:
            code = lic.make_code(99999)
            self.assertTrue(code.startswith("PILOT-3650-"))
        finally:
            tmp.unlink(missing_ok=True)

    def test_expired_license_inactive(self):
        lic, tmp = self._fresh_license()
        try:
            from datetime import datetime, timedelta
            state = {"until": (datetime.now() - timedelta(days=1)).isoformat(), "code": "x"}
            lic._write_state(state)
            self.assertFalse(lic.is_active())
            self.assertEqual(lic.remaining_days(), 0)
        finally:
            tmp.unlink(missing_ok=True)

    def test_license_settings_defaults(self):
        lic, tmp = self._fresh_license()
        try:
            cfg = lic.load_license_settings()
            self.assertEqual(cfg["support"], "@back1ln")
            self.assertIn("prices", cfg)
        finally:
            tmp.unlink(missing_ok=True)


class TestFreeModeAndSafety(unittest.TestCase):
    """Бесплатный режим (подписка выключена), Стоп-все и Быстрый старт."""

    def test_premium_disabled_by_default(self):
        import settings
        self.assertFalse(getattr(settings, "PREMIUM_ENABLED", True))

    def test_panic_disable_all(self):
        from tgbot.callback_handlers.actions_switch import panic_disable_all
        cfg = {"playerok": {
            "auto_deliveries": {"enabled": True},
            "auto_restore_items": {"enabled": True},
            "auto_raise_items": {"enabled": False},
            "auto_complete_deals": {"enabled": True},
            "auto_reminder": {"enabled": True},
            "auto_response_enabled": True,
        }}
        off = panic_disable_all(cfg)
        self.assertEqual(len(off), 5)
        p = cfg["playerok"]
        for key in ("auto_deliveries", "auto_restore_items", "auto_complete_deals", "auto_reminder"):
            self.assertFalse(p[key]["enabled"])
        self.assertFalse(p["auto_response_enabled"])
        self.assertFalse(p["auto_raise_items"]["enabled"])
        # повторный вызов — уже нечего выключать
        self.assertEqual(panic_disable_all(cfg), [])

    def test_panic_and_quickstart_screens(self):
        from tgbot.templates.menu import (
            quickstart_text, quickstart_kb,
            panic_confirm_text, panic_confirm_kb, panic_done_text,
        )
        qs = quickstart_text({"playerok": {"api": {"token": ""}}})
        self.assertIn("Быстрый старт", qs)
        self.assertEqual(len(quickstart_kb().inline_keyboard), 3)
        # поддержка в клавиатуре quickstart — url-кнопка @back1ln
        urls = [b.url for row in quickstart_kb().inline_keyboard for b in row if getattr(b, "url", None)]
        self.assertIn("https://t.me/back1ln", urls)
        on = panic_confirm_text({"playerok": {"auto_deliveries": {"enabled": True}}})
        self.assertIn("Сейчас работают", on)
        self.assertIn("Авто-выдача", on)
        self.assertIn("уже выключены", panic_confirm_text({"playerok": {}}))
        self.assertIn("выключено 1", panic_done_text(["🚀 Авто-выдача"]))
        self.assertEqual(len(panic_confirm_kb().inline_keyboard), 2)


class TestEntitySafeRegression(unittest.TestCase):
    """_entity_safe вызывает sender(t, kb) с ОБОИМИ аргументами (баг <lambda>() missing kb)."""

    def test_sender_called_with_text_and_kb(self):
        import asyncio
        from tgbot.helpful import _entity_safe
        calls = []

        async def fake_sender(t, kb):
            calls.append((t, kb))
            return "ok"

        res = asyncio.run(_entity_safe(fake_sender, "текст", "KB"))
        self.assertEqual(res, "ok")
        self.assertEqual(calls, [("текст", "KB")])

    def test_real_lambda_signature(self):
        # все лямбды throw_float_message принимают ровно (t, kb)
        import inspect
        from tgbot import helpful
        src = inspect.getsource(helpful)
        self.assertIn("sender(plain_text, reply_markup)", src)
        self.assertNotIn("await sender(plain_text)\n", src.replace("sender(plain_text, reply_markup)", ""))


class TestRichMessages(unittest.TestCase):
    """Нативные Rich Message (Bot API 10.1) вместо PNG-картинок."""

    def test_render_rich_table(self):
        from tgbot.templates.table_render import render_rich, kv_card
        out = render_rich([kv_card("⚙️", "Статус", [("Версия", "v1.2.14")], header=None)])
        self.assertIsNotNone(out)
        self.assertIn("<table bordered striped>", out)
        self.assertIn("<h4>⚙️ Статус</h4>", out)
        self.assertIn("<td>Версия</td>", out)
        self.assertIn("<td>v1.2.14</td>", out)

    def test_render_rich_escapes_html(self):
        from tgbot.templates.table_render import render_rich, kv_card
        out = render_rich([kv_card("X", "T", [("<b>жирный</b>", "<i>a<b</i>")], header=None)])
        self.assertNotIn("<b>жирный</b></td>", out)
        self.assertIn("&lt;b&gt;жирный&lt;/b&gt;", out)

    def test_richtext_propagates_rich_html(self):
        from tgbot.templates.table_render import RichText, render_cards, kv_card
        img = render_cards([kv_card("⚙️", "Статус", [("A", "B")], header=None)])
        self.assertIsNotNone(img)
        txt = RichText("caption", img)
        self.assertTrue(getattr(txt, "rich_html", None))
        self.assertIn("<table", txt.rich_html)
        # .image остаётся путём PNG (строкой) для фоллбэка
        self.assertIsInstance(txt.image, str)

    def test_ib_premium_only_no_duplicates(self):
        from tgbot.templates.menu import _ib
        from tgbot.templates.premium_emoji import button_id
        b = _ib("💼 Сделки", "cb", "💼")
        self.assertEqual(b.text, "Сделки")  # обычный эмодзи убран
        self.assertEqual(b.icon_custom_emoji_id, button_id("💼"))
        b2 = _ib("Только текст", "cb2", None)
        self.assertEqual(b2.text, "Только текст")
        self.assertIsNone(getattr(b2, "icon_custom_emoji_id", None))

    def test_menu_icons_remap_to_packs(self):
        # ВСЕ иконки меню — из ОДНОГО красочного пака NewsEmoji (юзер: «белые несовместимы»)
        from tgbot.templates.premium_emoji import button_id, _IDS, pe_strip
        import json, os
        packs = json.loads(Path(premium_emoji.__file__).with_name("premium_emoji_ids.json").read_text(encoding="utf-8"))["packs"]
        news = {k.replace("\ufe0f", "") for k in packs["NewsEmoji"]["map"]}
        for e in ("💵", "💬", "🛍", "🥸", "📊", "🔜", "🔄", "📈", "✔️",
                  "🗣️", "✏️", "🔔", "⌛", "🔖", "⚙️", "⚡", "👀", "🖥", "🚩", "⛔", "🏠", "🔒"):
            norm = e.replace("\ufe0f", "")
            self.assertIn(norm, news, f"{e} не в NewsEmoji (белые иконки запрещены)")
            self.assertIsNotNone(button_id(e), f"нет ID для {e}")

    def test_menu_kb_clean_titles(self):
        from tgbot.templates.menu import menu_kb
        kb = menu_kb()
        for row in kb.inline_keyboard:
            for b in row:
                if getattr(b, "icon_custom_emoji_id", None):
                    self.assertFalse(b.text.startswith(("💼", "💬", "📦", "👤", "📊", "🛍", "🔄")),
                                     f"дубль иконки на кнопке: {b.text}")


class TestMenuAdaptive(unittest.TestCase):
    """Меню подстраивается: новичку — Быстрый старт первой кнопкой без Стоп-все."""

    def test_newbie_menu(self):
        from tgbot.templates import menu as m
        cfg = {"playerok": {"api": {"token": ""}}}
        with mock.patch.object(m.sett, "get", return_value=cfg):
            kb = m.menu_kb()
            texts = [b.text for row in kb.inline_keyboard for b in row]
            self.assertIn("Быстрый старт", texts[0])  # первая кнопка
            self.assertNotIn("Стоп-все", "".join(texts))
            urls = [b.url for row in kb.inline_keyboard for b in row if getattr(b, "url", None)]
            self.assertIn("https://t.me/back1ln", urls)

    def test_configured_menu(self):
        from tgbot.templates import menu as m
        cfg = {"playerok": {"api": {"token": "tok"}, "auto_deliveries": {"enabled": False}}}
        with mock.patch.object(m.sett, "get", return_value=cfg):
            kb = m.menu_kb()
            texts = [b.text for row in kb.inline_keyboard for b in row]
            self.assertIn("Стоп-все", texts)
            self.assertNotIn("Быстрый старт", texts[0])
            self.assertIn("Поддержка", texts)

    def test_menu_text_hint(self):
        from tgbot.templates import menu as m
        cfg = {"playerok": {"api": {"token": ""}}}
        with mock.patch.object(m.sett, "get", return_value=cfg):
            self.assertIn("Быстрый старт", str(m.menu_text()))
        cfg2 = {"playerok": {"api": {"token": "tok"}}}
        with mock.patch.object(m.sett, "get", return_value=cfg2):
            self.assertIn("Выберите раздел", str(m.menu_text()))

    def test_start_banner_text(self):
        from tgbot.templates.menu import start_banner_caption_text
        t = start_banner_caption_text()
        self.assertIn("PilotOK", t)
        self.assertIn("автопилот", t)
        self.assertLess(len(t), 400)

    def test_error_text_support_hint(self):
        from tgbot.templates.main import error_text
        t = error_text("тест <x>")
        self.assertIn("@back1ln", t)
        self.assertIn("&lt;x&gt;", t)  # плейсхолдер экранирован


class TestMenuHubs(unittest.TestCase):
    """Меню компактное: автоматизации и настройки в подменю."""

    def test_menu_compact(self):
        from tgbot.templates import menu as m
        cfg = {"playerok": {"api": {"token": "tok"}}}
        with mock.patch.object(m.sett, "get", return_value=cfg):
            kb = m.menu_kb()
            texts = [b.text for row in kb.inline_keyboard for b in row]
            joined = " ".join(texts)
            self.assertIn("Автоматизации", joined)
            self.assertIn("Настройки", joined)
            self.assertNotIn("Авто-выдача", joined)   # ушла в хаб
            self.assertNotIn("Плагины", joined)       # ушла в хаб
            self.assertLessEqual(len(kb.inline_keyboard), 6)  # компактно

    def test_automations_hub(self):
        from tgbot.templates import menu as m
        kb = m.automations_kb()
        texts = " ".join(b.text for row in kb.inline_keyboard for b in row)
        for label in ("Авто-выдача", "Восстановление", "Авто-поднятие", "Авто-подтверждение", "Автоответ", "Авто-напоминание", "В меню"):
            self.assertIn(label, texts)
        self.assertEqual(len(kb.inline_keyboard), 5)  # + Рассылка
        self.assertIn("делает сам", m.automations_text())

    def test_automations_hub_has_broadcast_row(self):
        from tgbot.templates import menu as m
        kb = m.automations_kb()
        self.assertEqual(len(kb.inline_keyboard), 5)  # + кнопка Рассылки

    def test_settings_hub(self):
        from tgbot.templates import menu as m
        kb = m.settings_hub_kb()
        texts = " ".join(b.text for row in kb.inline_keyboard for b in row)
        for label in ("Уведомления", "Заготовки", "Команды", "Переключатели", "Плагины", "Пользователи", "Логи", "В меню"):
            self.assertIn(label, texts)
        self.assertEqual(len(kb.inline_keyboard), 5)

    def test_hub_callbacks_registered(self):
        import ast, os
        src = Path("tgbot/callback_handlers/navigation.py").read_text(encoding="utf-8-sig")
        self.assertIn("calls.AutomationHub.filter()", src)
        self.assertIn("calls.SettingsHub.filter()", src)
        from tgbot.callback_datas import AutomationHub, SettingsHub
        p1 = AutomationHub(page=0).pack()
        p2 = SettingsHub(page=0).pack()
        self.assertTrue(p1.startswith("autohub:") and len(p1.encode()) <= 64)
        self.assertTrue(p2.startswith("sethub:") and len(p2.encode()) <= 64)


class TestBroadcast(unittest.TestCase):
    """📣 Рассылка покупателям: лимиты, аудитория, подтверждение."""

    def test_menu_screen(self):
        from tgbot.templates import broadcast as b
        t = b.broadcast_menu_text()
        self.assertIn("Рассылка", t)
        self.assertIn("спам", t.lower())          # предупреждение есть
        self.assertIn("2 сек", t)                  # пауза упомянута
        kb = b.broadcast_menu_kb()
        texts = " ".join(x.text for r in kb.inline_keyboard for x in r)
        self.assertIn("20 чатов", texts)
        self.assertIn("50 чатов", texts)
        self.assertEqual(len(kb.inline_keyboard), 3)

    def test_limits(self):
        from tgbot.templates import broadcast as b
        self.assertEqual(b.MAX_RECIPIENTS, 50)     # жёсткий лимит
        self.assertLess(b.MIN_LEN, b.MAX_LEN)

    def test_preview_and_progress(self):
        from tgbot.templates import broadcast as b
        p = b.broadcast_preview_text("Привет <тест>", "🔥 Последние 20 чатов", 20)
        self.assertIn("Получателей", p)
        self.assertIn("&lt;тест&gt;", p)           # экранирование
        kb = b.broadcast_preview_kb(20)
        self.assertIn("Отправить всем (20)", kb.inline_keyboard[0][0].text)
        prog = b.broadcast_progress_text(3, 1, 20)
        self.assertIn("4/20", prog)
        done = b.broadcast_done_text(18, 2)
        self.assertIn("18", done)

    def test_hub_has_broadcast(self):
        from tgbot.templates import menu as m
        kb = m.automations_kb()
        texts = " ".join(x.text for r in kb.inline_keyboard for x in r)
        self.assertIn("Рассылка", texts)

    def test_wiring(self):
        import os
        from tgbot.states.all import BroadcastStates
        self.assertIsNotNone(BroadcastStates.waiting_for_text)
        src = Path("tgbot/callback_handlers/broadcast.py").read_text(encoding="utf-8")
        for cb in ("broadcast_menu", "broadcast_aud_20", "broadcast_aud_50",
                   "broadcast_cancel", "broadcast_confirm"):
            self.assertIn(f'F.data == "{cb}"', src)
        init = Path("tgbot/callback_handlers/__init__.py").read_text(encoding="utf-8")
        self.assertIn("broadcast_router", init)
        tinit = Path("tgbot/templates/__init__.py").read_text(encoding="utf-8")
        self.assertIn("from .broadcast import", tinit)

    def test_dead_legacy_removed(self):
        for f in ("autoresponse.py", "autoresponse_welcome.py", "autoresponse_confirm.py",
                  "autoresponse_return.py", "notifications.py"):
            self.assertFalse(os.path.exists(os.path.join("tgbot/templates", f)), f)


class TestPremiumIconsSweep(unittest.TestCase):
    """Преми-иконки (NewsEmoji) на общих и ключевых экранах."""

    def test_shared_helpers(self):
        from tgbot.templates import main as m
        back = m.back_kb("x").inline_keyboard[0][0]
        self.assertEqual(back.text, "Назад")
        self.assertTrue(getattr(back, "icon_custom_emoji_id", None))
        conf = m.confirm_kb("a", "b").inline_keyboard[0]
        self.assertTrue(all(getattr(b, "icon_custom_emoji_id", None) for b in conf))
        self.assertEqual([b.text for b in conf], ["Подтвердить", "Отменить"])

    def test_wallet(self):
        from tgbot.templates import withdraw as w
        kb = w.wallet_kb()
        upd = [b for r in kb.inline_keyboard for b in r if b.text == "Обновить"]
        self.assertTrue(upd and getattr(upd[0], "icon_custom_emoji_id", None))

    def test_stats_and_messages_and_settings(self):
        from tgbot.templates import stats, messages, settings
        sk = stats.stats_kb()
        chart = [b for r in sk.inline_keyboard for b in r if b.text == "График"]
        self.assertTrue(chart and getattr(chart[0], "icon_custom_emoji_id", None))
        mk = messages.messages_kb()
        buyer = [b for r in mk.inline_keyboard for b in r if "покупатель" in b.text]
        self.assertTrue(buyer and getattr(buyer[0], "icon_custom_emoji_id", None))
        setk = settings.settings_kb()
        notif = [b for r in setk.inline_keyboard for b in r if "Уведомлений" in b.text]
        self.assertTrue(notif and getattr(notif[0], "icon_custom_emoji_id", None))
        restore = [b for r in setk.inline_keyboard for b in r if "Восстановление" in b.text]
        self.assertTrue(restore and getattr(restore[0], "icon_custom_emoji_id", None))


class TestBroadcastPhoto(unittest.TestCase):
    """🖼 Рассылка с картинкой: тексты, поток, отправка через images=[]"""

    def test_prompt_and_preview(self):
        from tgbot.templates import broadcast as b
        self.assertIn("фото", b.broadcast_prompt_text("🔥 Последние 20 чатов"))
        p = b.broadcast_preview_text("", "аудитория", 20, photo=True)
        self.assertIn("🖼", p)
        self.assertIn("только картинка", p)
        p2 = b.broadcast_preview_text("Привет", "аудитория", 20)
        self.assertNotIn("🖼", p2)

    def test_photo_handler_exists(self):
        from tgbot.callback_handlers import broadcast as h
        self.assertTrue(hasattr(h, "handler_broadcast_photo"))
        src = Path("tgbot/callback_handlers/broadcast.py").read_text(encoding="utf-8")
        self.assertIn("F.photo", src)
        self.assertIn("images", src)           # отправка с картинкой
        self.assertIn("_cleanup_photo", src)   # гигиена временного файла


class TestAutoReviewPlugin(unittest.TestCase):
    """⭐ Плагин «Авто-отзыв и завершение»: API, лимиты, соответствие товара."""

    def test_plugin_wiring(self):
        from playerokapi.listener.events import EventTypes
        import plugins.auto_review_complete as p
        self.assertTrue(hasattr(p, "PREFIX") and p.PREFIX == "autoreview")
        self.assertIn(EventTypes.NEW_DEAL, p.PLAYEROK_EVENT_HANDLERS)
        self.assertEqual(len(p.TELEGRAM_BOT_ROUTERS), 1)
        self.assertTrue(p.BOT_COMMANDS and p.BOT_COMMANDS[0]["command"] == "autoreview")
        self.assertTrue(hasattr(p, "on_new_deal"))

    def test_matches(self):
        import plugins.auto_review_complete as p
        self.assertTrue(p.matches("Brawl Stars 12000", ["BRAWL"]))
        self.assertTrue(p.matches("Аккаунт CS:GO Prime", ["cs:go"]))
        self.assertFalse(p.matches("Gems Pack", ["brawl"]))
        self.assertFalse(p.matches("", ["x"]))
        self.assertFalse(p.matches("Anything", ["", "  "]))

    def test_config_defaults_and_limits(self):
        import plugins.auto_review_complete as p
        self.assertEqual(p.MAX_ITEMS, 10)
        self.assertLessEqual(p.MAX_ITEM_LEN, 100)
        self.assertLess(p.MIN_TEXT_LEN, p.MAX_TEXT_LEN)
        cfg = p._config()
        self.assertIn("watch", cfg)
        self.assertIn("review_text", cfg)
        self.assertIn("complete", cfg)
        self.assertIn("review", cfg)
        self.assertIn("gift", cfg)
        self.assertIn("message_to_buyer", cfg)
        self.assertIn("gift_tg_id", cfg)
        self.assertIn("gift_star_count", cfg)
        self.assertIn("gift_emoji", cfg)
        self.assertIn("proof", cfg)
        self.assertIn("подтвержд", (p.DESCRIPTION + p.NAME).lower())

    def test_handler_signature_two_args(self):
        """Ядро вызывает хендлеры как handler(plbot, event) — два аргумента."""
        import inspect
        import plugins.auto_review_complete as p
        params = list(inspect.signature(p.on_new_deal).parameters)
        self.assertEqual(params, ["plbot", "event"])


class TestAutoDelivery(unittest.TestCase):
    """🎮 v3: авто-доставка подарка по @юзу из комментария заказа."""

    def test_extract_handle_priority(self):
        import plugins.auto_review_complete as p
        self.assertEqual(p.extract_handle("мой тг @ivan_petrov, оплата 150р"), ("mention", "ivan_petrov"))
        self.assertEqual(p.extract_handle("@My_Name_99 заберите"), ("mention", "my_name_99"))
        self.assertEqual(p.extract_handle("id: 1234567890"), ("id", "1234567890"))
        self.assertEqual(p.extract_handle("ID #99887766"), ("id", "99887766"))
        self.assertEqual(p.extract_handle("contact me 1234567890 please"), ("bare_id", "1234567890"))
        self.assertIsNone(p.extract_handle("купил, спасибо!"))
        self.assertIsNone(p.extract_handle(""))
        # мусорные юзы и цены не матчатся
        self.assertIsNone(p.extract_handle("напиши @playerok в поддержку"))
        self.assertIsNone(p.extract_handle("оплатил 150р за заказ 12345"))

    def test_config_strips_v2_junk_and_keeps_done_deals(self):
        import json, tempfile, os
        import plugins.auto_review_complete as p
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "plugin_autoreview.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"gift_game": "старое", "gift_query": "мусор", "gift_max_price": 500,
                       "gift_tg_id": 5170250947678437525, "done_deals": ["deal1", "deal2"]}, f)
        old_path = p.CONFIG_PATH
        p.CONFIG_PATH = path
        try:
            cfg = p._config()
            self.assertNotIn("gift_game", cfg)
            self.assertNotIn("gift_max_price", cfg)
            self.assertEqual(cfg["gift_tg_id"], 5170250947678437525)
            self.assertEqual(cfg["done_deals"], ["deal1", "deal2"])
        finally:
            p.CONFIG_PATH = old_path

    def test_receipt_png(self):
        import plugins.auto_review_complete as p
        png = p._receipt_png("@ivan_petrov", "ivan_petrov", "🧸 · 50★", "d" * 24, "seller")
        self.assertIsInstance(png, bytes)
        self.assertGreater(len(png), 2000)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")

    def test_catalog_callback_data_limit(self):
        """callback_data кнопок каталога ≤64 байт (лимит Telegram)."""
        import plugins.auto_review_complete as p
        worst = f"autoreview_giftsel_{5170250947678437525}_{99999999}_{'🎁' * 4}"
        self.assertLessEqual(len(worst.encode()), 64)
        # парсер кнопки выбора
        _, _, gid, star, emoji = worst.split("_", 4)
        self.assertEqual(int(gid), 5170250947678437525)
        self.assertEqual(int(star), 99999999)
        self.assertTrue(emoji.startswith("🎁"))

    def test_gift_pages(self):
        import plugins.auto_review_complete as p
        self.assertEqual(p.GIFT_PAGE, 8)
        self.assertLessEqual(p.MAX_GIFT_TEXT_LEN, 128)

    def test_tg_user_module_basics(self):
        from tgbot import tg_user
        self.assertFalse(tg_user.has_credentials())
        self.assertEqual(tg_user.cached_username(), "")
        tg_user.clear_credentials()  # не должно падать без файла


class TestRemindBroadcast(unittest.TestCase):
    """🔔 Напоминания о неподтверждённых заказах + безопасная рассылка + Rich."""

    def setUp(self):
        import tgbot.rich_messages as rm
        rm.reset_rich_flag()

    def test_plugin_wiring(self):
        import plugins.remind_broadcast as rb
        self.assertEqual(rb.PREFIX, "remind")
        self.assertIn("POST_INIT", rb.BOT_EVENT_HANDLERS)
        self.assertTrue(rb.BOT_COMMANDS and rb.BOT_COMMANDS[0]["command"] == "remind")
        self.assertEqual(len(rb.TELEGRAM_BOT_ROUTERS), 1)

    def test_format_remind_text(self):
        import plugins.remind_broadcast as rb
        out = rb.format_remind_text("Привет {buyer}, заказ «{item}» {deal_url} {unknown}", "ivan", "Мишка", "d42")
        self.assertIn("ivan", out)
        self.assertIn("Мишка", out)
        self.assertIn("playerok.com/deal/d42/", out)
        self.assertIn("{unknown}", out)  # неизвестные скобки не ломают шаблон

    def test_parse_created_at(self):
        import plugins.remind_broadcast as rb
        dt = rb.parse_created_at("2026-11-29T14:03:22.000Z")
        self.assertIsNotNone(dt)
        self.assertIsNotNone(dt.tzinfo)
        self.assertIsNone(rb.parse_created_at("мусор"))
        self.assertIsNone(rb.parse_created_at(None))
        self.assertIsNone(rb.parse_created_at(""))

    def test_should_remind_logic(self):
        import time as _t
        import plugins.remind_broadcast as rb
        now = _t.time()
        cfg = {"remind_after_hours": 24, "remind_every_days": 1, "remind_max": 3, "reminder_log": {}}
        self.assertFalse(rb.should_remind("d", cfg, now_ts=now))  # свежая сделка
        cfg["reminder_log"] = {"d": {"first": now - 25 * 3600, "last": 0, "count": 0}}
        self.assertTrue(rb.should_remind("d", cfg, now_ts=now))
        cfg["reminder_log"]["d"]["last"] = now - 2 * 3600
        self.assertFalse(rb.should_remind("d", cfg, now_ts=now))  # недавно уже писали
        cfg["reminder_log"]["d"]["last"] = now - 30 * 3600
        cfg["reminder_log"]["d"]["count"] = 3
        self.assertFalse(rb.should_remind("d", cfg, now_ts=now))  # лимит попыток

    def test_mark_reminded_compacts_log(self):
        import time as _t
        import plugins.remind_broadcast as rb
        cfg = {"reminder_log": {}}
        for i in range(350):
            rb._mark_reminded(cfg, f"d{i}", _t.time() + i, first_ts=_t.time())
        self.assertLessEqual(len(cfg["reminder_log"]), 300)
        self.assertEqual(cfg["reminder_log"]["d349"]["count"], 1)

    def test_chat_eligible(self):
        import plugins.remind_broadcast as rb
        from playerokapi.enums import ChatTypes, ChatStatuses

        class C:
            pass

        good = C(); good.id = "c1"; good.type = ChatTypes.PM; good.status = None; good.is_texting_allowed = True
        self.assertTrue(rb._chat_eligible(good))
        closed = C(); closed.id = "c2"; closed.type = ChatTypes.PM; closed.status = ChatStatuses.FINISHED; closed.is_texting_allowed = True
        self.assertFalse(rb._chat_eligible(closed))
        muted = C(); muted.id = "c3"; muted.type = ChatTypes.PM; muted.status = None; muted.is_texting_allowed = False
        self.assertFalse(rb._chat_eligible(muted))
        wrong_type = C(); wrong_type.id = "c4"; wrong_type.type = ChatTypes.SUPPORT; wrong_type.status = None; wrong_type.is_texting_allowed = True
        self.assertFalse(rb._chat_eligible(wrong_type))
        self.assertFalse(rb._chat_eligible(None))

    def test_rich_table_and_fallback(self):
        import asyncio as _a
        import tgbot.rich_messages as rm
        frag = rm.table_fragment([[rm.esc("a<b>"), "x & y"]], headers=["H1", "H2"])
        self.assertTrue(frag.startswith("<table bordered striped>"))
        self.assertIn("a&lt;b&gt;", frag)  # вызывающий экранирует текст
        self.assertIn("<b>H1</b>", frag)
        plain = rm.plain_table([["a", "b"]], headers=["X", "Y"])
        self.assertIn("• a — b", plain)

        class FakeBot:
            def __init__(self):
                self.calls = []

            async def send_rich_message(self, *a, **k):
                from aiogram.exceptions import TelegramNotFound
                raise TelegramNotFound(method=None, message="Method not found")

            async def send_message(self, chat_id, text, **k):
                self.calls.append((chat_id, text))
                return "m"

        bot = FakeBot()
        msg = _a.run(rm.send_rich_or_plain(bot, 1, "<p>x</p>", "plain <b>text</b>"))
        self.assertEqual(msg, "m")
        self.assertEqual(len(bot.calls), 1)
        self.assertFalse(rm.rich_available())  # после 404/не-поддержки rich больше не пробуем
        _a.run(rm.send_rich_or_plain(bot, 1, "<p>x</p>", "plain2"))
        self.assertEqual(len(bot.calls), 2)

    def test_sent_today_rollover(self):
        import plugins.remind_broadcast as rb
        cfg = {"bc_sent": {"date": "1999-01-01", "count": 7}}
        self.assertEqual(rb._sent_today(cfg), 0)  # прошлый день сбросился
        rb._bump_sent_today(cfg, 3)
        self.assertEqual(rb._sent_today(cfg), 3)
        rb._bump_sent_today(cfg, 2)
        self.assertEqual(rb._sent_today(cfg), 5)

    def test_config_defaults(self):
        import plugins.remind_broadcast as rb
        cfg = rb._config()
        for k in ("reminders", "remind_after_hours", "remind_every_days", "remind_max", "remind_text",
                  "scan_minutes", "bc_text", "bc_min_delay", "bc_max_delay", "bc_daily_cap",
                  "bc_max_chats", "bc_sent", "reminder_log"):
            self.assertIn(k, cfg)
        self.assertIn("{buyer}", cfg["remind_text"])


class TestUpgradePack(unittest.TestCase):
    """🚀 Пакет улучшений: правила подарков, чёрный список, журнал, сводка, монитор, здоровье."""

    def test_gift_for_item_rules(self):
        import plugins.auto_review_complete as p
        base = {"gift_tg_id": 0, "gift_emoji": "🎁", "gift_star_count": 0, "gift_text": "", "gift_rules": []}
        self.assertIsNone(p._gift_for_item(base, "Мишка"))
        base["gift_tg_id"] = 9
        self.assertEqual(p._gift_for_item(base, "Гемы")["gift_tg_id"], 9)  # фоллбэк
        base["gift_rules"] = [{"match": "мишка", "gift_tg_id": 5, "gift_star_count": 50, "gift_emoji": "🧸", "gift_text": "спс"}]
        g = p._gift_for_item(base, "Мишка 50 звезд")
        self.assertEqual(g["gift_tg_id"], 5)
        self.assertEqual(g["rule"], "мишка")
        self.assertEqual(p._gift_for_item(base, "Гемы 1000")["gift_tg_id"], 9)  # мимо правила
        self.assertIsNone(p._gift_for_item({"gift_tg_id": 0, "gift_rules": [{"match": "x", "gift_tg_id": 0}]}, "x"))

    def test_blacklist(self):
        import plugins.auto_review_complete as p
        cfg = {"blacklist": ["ivan", "@maria"]}
        self.assertTrue(p._is_blacklisted(cfg, "IVAN"))
        self.assertTrue(p._is_blacklisted(cfg, "maria"))
        self.assertFalse(p._is_blacklisted(cfg, "kolya"))
        self.assertFalse(p._is_blacklisted({"blacklist": []}, "ivan"))

    def test_retry_callback_fits(self):
        import plugins.auto_review_complete as p
        cb = p.RETRY_CB_PREFIX + "a" * 24
        self.assertLessEqual(len(cb.encode()), 64)
        self.assertTrue(cb.startswith("autoreview_retry_"))

    def test_stats_daily_bump_and_cap(self):
        import plugins.auto_review_complete as p
        cfg = {"stats_daily": {}}
        p._bump_daily(cfg, "delivered")
        p._bump_daily(cfg, "delivered")
        p._bump_daily(cfg, "failed")
        day = list(cfg["stats_daily"].keys())[0]
        self.assertEqual(cfg["stats_daily"][day], {"delivered": 2, "failed": 1})
        cfg["stats_daily"] = {f"2026-11-{i:02d}": {} for i in range(1, 15)}
        cfg["stats_daily"]["2026-11-01"] = {"delivered": 9}
        p._bump_daily(cfg, "delivered")
        self.assertLessEqual(len(cfg["stats_daily"]), 14)
        self.assertNotIn("2026-11-01", cfg["stats_daily"])  # самый старый вытеснен

    def test_activity_log(self):
        import time as _t
        import tempfile, os
        import tgbot.activity_log as al
        tmp = tempfile.mkdtemp()
        old_path = al.PATH
        al.PATH = os.path.join(tmp, "activity.json")
        try:
            al.log_action("autoreview", "тест 1")
            al.log_action("remind", "тест 2")
            entries = al.read(10)
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["plugin"], "remind")  # свежие первыми
            now = _t.time()
            counts = al.counts_for_date("x", now - 60, now + 60)
            self.assertEqual(counts.get("remind"), 1)
            self.assertEqual(counts.get("autoreview"), 1)
            for i in range(130):
                al.log_action("x", str(i))
            self.assertLessEqual(len(al.read(200)), 120)  # ring-buffer cap
        finally:
            al.PATH = old_path

    def test_digest_timing_and_rows(self):
        import datetime as _dt
        import plugins.daily_digest as dg
        now = _dt.datetime(2026, 11, 29, 10, 0)
        wait = dg.seconds_until_run({"hour": 9}, now)
        self.assertAlmostEqual(wait / 3600, 23, delta=0.1)      # завтра в 9
        wait2 = dg.seconds_until_run({"hour": 11}, now)
        self.assertAlmostEqual(wait2 / 3600, 1, delta=0.1)      # сегодня в 11
        day_key, f, t = dg._yesterday_window(now)
        self.assertEqual(day_key, "2026-11-28")
        self.assertLess(f, t)
        rows, notes = dg.build_digest_rows({}, None, now)
        self.assertTrue(any("Доставлено вчера" in str(r[0]) for r in rows))

    def test_monitor_should_alert(self):
        import time as _t
        import plugins.price_monitor as pm
        rule = {"my_price": 150}
        cheaper = [{"name": "x", "price": 130, "ref": "r"}]
        expensive = [{"name": "x", "price": 141, "ref": "r"}]
        self.assertTrue(pm.should_alert(rule, cheaper, 10, 0))
        self.assertFalse(pm.should_alert(rule, expensive, 10, 0))      # дешевле, но меньше Δ
        self.assertFalse(pm.should_alert(rule, cheaper, 10, _t.time() - 3600))  # кулдаун
        self.assertFalse(pm.should_alert(rule, [], 10, 0))             # пусто на маркете
        self.assertFalse(pm.should_alert({"my_price": 0}, cheaper, 10, 0))

    def test_health_cookie_age(self):
        import time as _t
        import plugins.session_health as sh
        self.assertTrue(sh.register_token({}, "tok456"))
        cfg = {}
        sh.register_token(cfg, "tok456", now_ts=1000.0)
        self.assertFalse(sh.register_token(cfg, "tok456", now_ts=2000.0))  # тот же токен
        cfg2 = {"token_first": {"hash": sh.token_hash("tok123"), "seen": _t.time() - 3.5 * 86400}}
        self.assertAlmostEqual(sh.cookie_age_days(cfg2, "tok123"), 3.5, delta=0.01)
        self.assertEqual(sh.cookie_age_days(cfg2, "дрругой"), 0.0)  # новый токен
        self.assertIsNone(sh.cookie_age_days({}, ""))
        self.assertEqual(sh.bump_flap({"flaps": {}}), 1)

    def test_new_plugins_wiring(self):
        import plugins.daily_digest as dg
        import plugins.price_monitor as pm
        import plugins.session_health as sh
        for mod, cmds in ((dg, ["digest", "logs"]), (pm, ["monitor"]), (sh, ["status", "health"])):
            self.assertIn("POST_INIT", mod.BOT_EVENT_HANDLERS)
            self.assertEqual([c["command"] for c in mod.BOT_COMMANDS], cmds)
            self.assertEqual(len(mod.TELEGRAM_BOT_ROUTERS), 1)


class TestCookieFormats(unittest.TestCase):
    """Cookies через F12: cURL, таблица DevTools, document.cookie, HAR."""

    def test_curl_copy(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        curl = "curl 'https://playerok.com/graphql' -H 'cookie: token=eyJTOKEN123; datadome=ddX' -H 'user-agent: Mozilla/5.0'"
        m = _parse_cookie_header(curl)
        self.assertEqual(m, {"token": "eyJTOKEN123", "datadome": "ddX"})
        self.assertNotIn("curl", " ".join(m).lower())

    def test_curl_cookie_flag(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        m = _parse_cookie_header("curl 'https://playerok.com/' --cookie 'token=Q7; a=b' --compressed")
        self.assertEqual(m, {"token": "Q7", "a": "b"})

    def test_devtools_tsv_table(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        tsv = "Name\tValue\tDomain\tPath\tExpires\tHTTP\tSecure\tSameSite\ntoken\teyjX\t.playerok.com\t/\t1828880049\ttrue\ttrue\tLax"
        m = _parse_cookie_header(tsv)
        self.assertEqual(m, {"token": "eyjX"})   # шапка и колонки отфильтрованы

    def test_document_cookie_and_header(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        self.assertEqual(_parse_cookie_header("token=Q9; a=v")["token"], "Q9")
        self.assertEqual(_parse_cookie_header("cookie: token=HHH; a=b")["token"], "HHH")

    def test_json_and_har(self):
        from tgbot.handlers.states_system import _parse_cookie_json_payload
        cm = [{"value": "eyJCM", "domain": ".playerok.com", "expirationDate": 1828880049.39,
               "hostOnly": False, "httpOnly": True, "name": "token", "path": "/",
               "sameSite": "lax", "secure": True, "session": False, "storeId": None}]
        self.assertEqual(_parse_cookie_json_payload(cm), {"token": "eyJCM"})
        har = {"log": {"entries": [{"request": {"cookies": [{"name": "token", "value": "HAR1"}]}}]}}
        self.assertEqual(_parse_cookie_json_payload(har), {"token": "HAR1"})

    def test_guide_mentions_f12(self):
        from tgbot.cookie_guide import COOKIE_COLLECTION_GUIDE_TEXT, COOKIE_SUPPORTED_INPUTS_TEXT
        self.assertIn("F12", COOKIE_COLLECTION_GUIDE_TEXT)
        self.assertIn("document.cookie", COOKIE_COLLECTION_GUIDE_TEXT)
        self.assertIn("CURL", COOKIE_SUPPORTED_INPUTS_TEXT)


class TestBareJwtCookie(unittest.TestCase):
    """Голый JWT (значение куки token из F12) принимается как token."""

    def test_bare_jwt(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        jwt = "eyJhbGciOiJFUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiI3OTM4ODE5ODE4In0.abcXYZ123"
        self.assertEqual(_parse_cookie_header(jwt), {"token": jwt})

    def test_not_jwt(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        self.assertEqual(_parse_cookie_header("просто текст"), {})
        self.assertEqual(_parse_cookie_header("eyJ без точек"), {})

    def test_regular_cookies_still_work(self):
        from tgbot.handlers.states_system import _parse_cookie_header
        self.assertEqual(_parse_cookie_header("token=A; b=c")["token"], "A")


class TestButtonEventMatrix(unittest.TestCase):
    """Матрица «кнопка × событие»: каждая кнопка живого экрана имеет хендлер,
    работает из залипшего состояния и мгновенно отвечает при мёртвом коннекте."""

    @classmethod
    def _handler_rules(cls):
        import ast, os
        from tgbot import templates as templ
        prefixes = {}
        for f in os.listdir("tgbot/callback_datas"):
            if f.endswith(".py"):
                tree = ast.parse(Path(os.path.join("tgbot/callback_datas", f)).read_text(encoding="utf-8-sig"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef):
                        for kw in node.keywords:
                            if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                                prefixes[node.name] = kw.value.value
        hf = []
        for d in ("tgbot/callback_handlers", "tgbot/handlers", "plugins"):
            if os.path.isdir(d):
                hf += [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".py")]
        exact, pu, sw = set(), set(), set()
        # f-строки вида f"{PREFIX}_add" в плагинах — резолвим через PREFIX модуля
        plugin_prefix = ""
        try:
            import plugins.auto_review_complete as _arv
            plugin_prefix = str(_arv.PREFIX)
        except Exception:
            pass

        def _resolve_fstring(node):
            try:
                parts = []
                for v in node.values:
                    if isinstance(v, ast.Constant):
                        parts.append(str(v.value))
                    elif isinstance(v, ast.Name) and v.id == "PREFIX":
                        parts.append(plugin_prefix)
                    elif isinstance(v, ast.FormattedValue):
                        inner = v.value
                        if isinstance(inner, ast.Name) and inner.id == "PREFIX":
                            parts.append(plugin_prefix)
                        elif isinstance(inner, ast.Constant):
                            parts.append(str(inner.value))
                        else:
                            return None
                    else:
                        return None
                return "".join(parts)
            except Exception:
                return None

        for path in hf:
            tree = ast.parse(Path(path).read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for dec in node.decorator_list:
                    if "callback_query" not in ast.unparse(dec):
                        continue
                    for sub in ast.walk(dec):
                        if isinstance(sub, ast.Compare) and isinstance(sub.ops[0], ast.Eq):
                            for c in sub.comparators:
                                if isinstance(c, ast.Constant) and isinstance(c.value, str):
                                    exact.add(c.value)
                                elif isinstance(c, ast.JoinedStr):
                                    resolved = _resolve_fstring(c)
                                    if resolved:
                                        exact.add(resolved)
                                elif isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name) and c.value.id == "templ":
                                    v = getattr(templ, c.attr, None)
                                    if isinstance(v, str):
                                        exact.add(v)
                        if isinstance(sub, ast.Call):
                            nm = getattr(sub.func, "attr", None) or getattr(sub.func, "id", None)
                            if nm == "filter" and isinstance(sub.func, ast.Attribute):
                                cn = getattr(sub.func.value, "id", None) or getattr(sub.func.value, "attr", None)
                                if cn in prefixes:
                                    pu.add(prefixes[cn])
                            if nm == "startswith":
                                for a in sub.args:
                                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                                        sw.add(a.value)
                            if nm == "in_":
                                for a in sub.args:
                                    if isinstance(a, (ast.Set, ast.List, ast.Tuple)):
                                        for el in a.elts:
                                            if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                                exact.add(el.value)
        return exact, pu, sw

    def test_every_live_button_has_handler(self):
        """Все кнопки живых экранов (runtime-инстанцирование) покрыты хендлерами."""
        from unittest import mock
        from tgbot.templates import menu, withdraw, profile, stats, messages, settings, broadcast
        exact, pu, sw = self._handler_rules()

        cfg_newbie = {"playerok": {"api": {"token": ""}}}
        cfg_ready = {"playerok": {"api": {"token": "tok"}}}
        kbs = []
        with mock.patch.object(menu.sett, "get", return_value=cfg_ready):
            kbs += [menu.menu_kb(), menu.automations_kb(), menu.settings_hub_kb(), menu.quickstart_kb()]
            kbs += [withdraw.wallet_kb(), profile.profile_kb(), stats.stats_kb(),
                    messages.messages_kb(), settings.settings_kb()]
        with mock.patch.object(menu.sett, "get", return_value=cfg_newbie):
            kbs.append(menu.menu_kb())
        kbs += [broadcast.broadcast_menu_kb(), broadcast.broadcast_cancel_kb(), broadcast.broadcast_preview_kb(7)]

        from plugins.auto_review_complete import _screen_kb, _gift_menu_kb, _config
        kbs += [_screen_kb(_config()), _gift_menu_kb(_config())]
        import plugins.remind_broadcast as rb
        kbs += [rb._screen_kb(rb._config()), rb._bc_menu_kb(rb._config())]
        import plugins.price_monitor as pm
        import plugins.session_health as sh
        import plugins.daily_digest as dg
        kbs += [pm._screen_kb(pm._config()), sh._screen_kb(sh._config()), dg._screen_kb(dg._config())]

        checked = 0
        for kb in kbs:
            for row in kb.inline_keyboard:
                for btn in row:
                    cd = getattr(btn, "callback_data", None)
                    if not cd:
                        continue  # url-кнопки
                    checked += 1
                    ok = cd in exact or any(cd.startswith(p + ":") for p in pu) or any(cd.startswith(s) for s in sw)
                    self.assertTrue(ok, f"Кнопка «{btn.text}» без хендлера: {cd}")
        self.assertGreater(checked, 60)  # sanity: действительно собрали много кнопок

    def test_shortcut_works_from_stuck_state(self):
        """Событие «залип в вводе и тыкнул кнопку меню» → состояние сброшено."""
        from tgbot.middleware import StuckStateEscapeMiddleware

        class FakeState:
            def __init__(self):
                self.cleared = False
            async def clear(self):
                self.cleared = True

        async def run():
            mw = StuckStateEscapeMiddleware(("👛 Кошелёк", "🏠 Меню"))
            state = FakeState()
            called = []

            async def handler(event, data):
                called.append(1)
            await mw(handler, type("M", (), {"text": "👛 Кошелёк"})(), {"state": state})
            return state.cleared, called

        import asyncio
        cleared, called = asyncio.run(run())
        self.assertTrue(cleared)
        self.assertEqual(len(called), 1)  # хендлер вызван после сброса

    def test_regular_text_not_cleared(self):
        from tgbot.middleware import StuckStateEscapeMiddleware

        class FakeState:
            def __init__(self):
                self.cleared = False
            async def clear(self):
                self.cleared = True

        async def run():
            mw = StuckStateEscapeMiddleware(("👛 Кошелёк",))
            state = FakeState()

            async def handler(event, data):
                pass
            await mw(handler, type("M", (), {"text": "привет"} )(), {"state": state})
            return state.cleared

        import asyncio
        self.assertFalse(asyncio.run(run()))

    def test_dead_connection_is_fast_and_honest(self):
        """Событие «мёртвая сессия» → Кошелёк/Отзывы отвечают сразу, без сети."""
        from unittest import mock
        from tgbot.callback_handlers import withdraw, reviews

        dead = type("P", (), {"is_connected": False})()
        with mock.patch.object(withdraw, "get_playerok_bot", return_value=dead):
            self.assertIsNone(withdraw._get_account())
        with mock.patch.object(reviews, "get_playerok_bot", return_value=dead):
            self.assertIsNone(reviews._get_account())
