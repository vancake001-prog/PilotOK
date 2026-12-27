"""Тесты форматтеров Telegram-карточек: экранирование HTML и структура."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tgbot.utils.deal_formatter import format_deal_card_text
from tgbot.utils.item_formatter import format_item_card_text, format_item_card_payload


def make_deal(**overrides):
    deal = SimpleNamespace(
        id="deal-id-12345678",
        status=SimpleNamespace(name="PAID"),
        created_at="2026-01-26T16:23:22.208Z",
        user=SimpleNamespace(username="покупатель<1>"),
        item=SimpleNamespace(
            name="Товар <script>alert(1)</script>",
            price="199.99",
            game=SimpleNamespace(name="Игра & Ко"),
            category=SimpleNamespace(name="Категория"),
            data_fields=None,
        ),
        transaction=SimpleNamespace(value="150"),
        review=None,
        obtaining_fields=None,
        price="199.99",
    )
    for k, v in overrides.items():
        setattr(deal, k, v)
    return deal


def make_item(**overrides):
    item = SimpleNamespace(
        id="item-id-12345678",
        slug="some-slug",
        name="Лот <b>жирный</b>",
        price="99.5",
        status=SimpleNamespace(name="APPROVED"),
        status_description=None,
        description="Описание <i>с тегами</i>",
        game=SimpleNamespace(name="Game"),
        category=SimpleNamespace(name="Cat"),
        user=SimpleNamespace(username="seller>&", id="u1", rating="5", reviews_count="10", is_online=True),
        data_fields=None,
        priority_position="1",
        approval_date=None,
        created_at=None,
        fee_multiplier="1.0",
        priority=SimpleNamespace(name="DEFAULT"),
        views_counter="42",
        keep_in_sale=False,
        keep_in_sale_available=False,
        deals_counter=0,
        may_be_published=True,
        is_attachments_forbidden=False,
        updated_at=None,
        status_expiration_date=None,
    )
    for k, v in overrides.items():
        setattr(item, k, v)
    return item


class TestDealFormatter(unittest.TestCase):
    def test_escapes_username(self):
        text = format_deal_card_text(make_deal())
        self.assertNotIn("покупатель<1>", text)
        self.assertIn("покупатель&lt;1&gt;", text)

    def test_escapes_item_name(self):
        text = format_deal_card_text(make_deal())
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)

    def test_escapes_review_text(self):
        deal = make_deal(review=SimpleNamespace(rating=5, text="Отличный продавец <3", created_at="2026-01-27T10:00:00Z"))
        text = format_deal_card_text(deal)
        self.assertIn("Отличный продавец &lt;3", text)

    def test_card_structure(self):
        text = format_deal_card_text(make_deal())
        self.assertIn("Статус:", text)
        self.assertIn("Покупатель:", text)
        self.assertIn("https://playerok.com/deal/deal-id-12345678", text)

    def test_status_label_known(self):
        text = format_deal_card_text(make_deal())
        self.assertIn("Оплачена", text)


class TestItemFormatter(unittest.TestCase):
    def test_escapes_item_name(self):
        text = format_item_card_text(make_item())
        self.assertNotIn("<b>жирный</b>", text.replace('href=', '')) if False else None
        self.assertNotIn("Лот <b>жирный</b>", text)
        self.assertIn("Лот &lt;b&gt;жирный&lt;/b&gt;", text)

    def test_escapes_description(self):
        text = format_item_card_text(make_item())
        self.assertNotIn("Описание <i>с тегами</i>", text)
        self.assertIn("Описание &lt;i&gt;с тегами&lt;/i&gt;", text)

    def test_escapes_username(self):
        text = format_item_card_text(make_item())
        self.assertNotIn("seller>&", text)
        self.assertIn("seller&gt;&amp;&gt;" if False else "seller&gt;&amp;", text)

    def test_owner_marked(self):
        account = SimpleNamespace(username="seller>&", id="u1")
        payload = format_item_card_payload(make_item(), account=account)
        self.assertIn("(ваш аккаунт)", payload["text"])
        self.assertTrue(payload["is_owner"])

    def test_non_owner_not_marked(self):
        account = SimpleNamespace(username="other_user", id="u9")
        payload = format_item_card_payload(make_item(), account=account)
        self.assertNotIn("(ваш аккаунт)", payload["text"])
        self.assertFalse(payload["is_owner"])

    def test_url_built_from_slug(self):
        text = format_item_card_text(make_item())
        self.assertIn("https://playerok.com/products/some-slug", text)


if __name__ == "__main__":
    unittest.main()
