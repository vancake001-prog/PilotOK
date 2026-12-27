"""Регрессии сборки PilotOK 1.2.15. Не требуется подключение к аккаунту."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import data
import settings
import plbot.stats as stats
from tgbot.templates import menu, stats as view


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'config.json'
        self.enterContext(patch.object(settings, '_READ_RETRY_DELAY', 0))

    def test_repair_nested(self):
        source = {'a': 'bad', 'b': 1, 'extra': 3}
        self.path.write_text(json.dumps(source))
        result = settings.get_json(str(self.path), {'a': {'on': True}, 'b': True})
        self.assertEqual(result, {'a': {'on': True}, 'b': True, 'extra': 3})
        self.assertIs(json.loads(self.path.read_text())['b'], True)
        self.assertEqual(json.loads(next(self.path.parent.glob('*.bak')).read_text()), source)

    def test_preserve_numbers(self):
        result = settings.restore_config({'goal': 13, 'chat_id': -123}, {'goal': 0.0, 'chat_id': ''})
        self.assertEqual(result, {'goal': 13.0, 'chat_id': '-123'})

    def test_invalid_root(self):
        self.path.write_text('[]')
        self.assertEqual(settings.get_json(str(self.path), {'x': 1}), {'x': 1})

    def test_unavailable_backup(self):
        self.path.write_text('bad')
        with patch.object(settings, '_backup_broken_file', return_value=None):
            with self.assertRaises(OSError):
                data.get_json(str(self.path), {})
        self.assertEqual(self.path.read_text(), 'bad')

    def test_io_error(self):
        self.path.write_text('{"saved":true}')
        with patch('builtins.open', side_effect=PermissionError()):
            data.get_json(str(self.path), {})
        self.assertTrue(json.loads(self.path.read_text())['saved'])

    def test_failed_serialization(self):
        data.set_json(str(self.path), {'x': 3})
        with self.assertRaises(TypeError):
            data.set_json(str(self.path), {'x': object()})
        self.assertEqual(json.loads(self.path.read_text()), {'x': 3})

    def test_defaults_independent(self):
        default = {'nested': []}
        data.get_json(str(self.path), default)['nested'].append(1)
        self.assertEqual(default['nested'], [])

    @unittest.skipIf(os.name == 'nt', 'POSIX only')
    def test_private(self):
        data.set_json(str(self.path), {})
        self.assertFalse(self.path.stat().st_mode & 0o077)

    def test_bom(self):
        self.path.write_text('{"x": 5}', encoding='utf-8-sig')
        self.assertEqual(data.get_json(str(self.path), {}), {'x': 5})


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.st = stats.Stats(**stats._from_legacy({'sales_month_count': 2, 'sales_month_sum': 600,
            'refund_month_sum': 150, 'month_key': stats._month_key_now(), 'sales_total_count': 5}))
        self.enterContext(patch.object(stats, '_stats', self.st))
        self.enterContext(patch.object(settings.Settings, 'get', return_value={'playerok': {'month_goal': 1200}}))

    def test_rollover_on_read(self):
        self.st.month_key = '2020-01'
        self.assertEqual(stats.get_stats().sales_month_count, 0)
        self.assertEqual(self.st.sales_total_count, 5)

    def test_amount(self):
        for n in ['NaN', '-Infinity', float('inf')]:
            self.assertEqual(stats._normalize_amount(n), 0)

    def test_dashboard(self):
        rows = dict(menu._menu_status_pairs())
        self.assertEqual(rows['🎯 Цель месяца'], '50.0%')
        self.assertEqual(rows['🌐 PlayerOK'], 'Не подключён')

    def test_fallback(self):
        with patch.object(view, '_get_balance_info', return_value=('0','0')), patch.object(view, 'render_cards', return_value=None):
            text = view.stats_text('month')
            self.assertIn('300.00₽', text)
            self.assertIn('25.0%', text)
            self.assertIn('Доля возвратов по сумме: —', view.stats_text('week'))

    def test_unreadable_stats(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(stats, '_save_blocked', False):
            path = Path(tmp) / 'stats.json'
            path.write_text('original')
            with patch.object(stats, 'STATS_FILE', str(path)), patch('builtins.open', side_effect=PermissionError()):
                stats.load_stats()
                stats.save_stats()
            self.assertEqual(path.read_text(), 'original')
