"""PilotOK — плагин App Store (автовыдача подарочных кодов и завершение заказа)."""
import asyncio
import json
import logging
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton as Button, InlineKeyboardMarkup as Keyboard
from playerokapi.enums import ItemDealStatuses
from playerokapi.listener.events import EventTypes

PREFIX = 'appstore'
VERSION = '1.2.0-beta.1'
NAME = 'App Store Коды'
DESCRIPTION = 'Автовыдача подарочных кодов App Store (48 стран с флагами и валютами) по номиналу с привязкой к товару и автозавершением заказа.'
AUTHORS = 'PilotOK'
LINKS = ''
ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / 'storage' / 'plugins' / PREFIX / 'codes.json'
LOCK = threading.RLock()
LOG = logging.getLogger('seal.appstore')
router = Router(name=PREFIX)

COUNTRIES = [
    ('AU', '🇦🇺', 'AUD'), ('AT', '🇦🇹', 'EUR'), ('AR', '🇦🇷', 'ARS'), ('BR', '🇧🇷', 'BRL'),
    ('BE', '🇧🇪', 'EUR'), ('GB', '🇬🇧', 'GBP'), ('VN', '🇻🇳', 'VND'), ('DE', '🇩🇪', 'EUR'),
    ('HK', '🇭🇰', 'HKD'), ('EU', '🇪🇺', 'EUR'), ('IL', '🇮🇱', 'ILS'), ('ES', '🇪🇸', 'EUR'),
    ('IT', '🇮🇹', 'EUR'), ('IE', '🇮🇪', 'EUR'), ('IN', '🇮🇳', 'INR'), ('ID', '🇮🇩', 'IDR'),
    ('KZ', '🇰🇿', 'KZT'), ('CA', '🇨🇦', 'CAD'), ('QA', '🇶🇦', 'QAR'), ('CN', '🇨🇳', 'CNY'),
    ('CO', '🇨🇴', 'COP'), ('CR', '🇨🇷', 'CRC'), ('KW', '🇰🇼', 'KWD'), ('MY', '🇲🇾', 'MYR'),
    ('MX', '🇲🇽', 'MXN'), ('NL', '🇳🇱', 'EUR'), ('NZ', '🇳🇿', 'NZD'), ('NO', '🇳🇴', 'NOK'),
    ('AE', '🇦🇪', 'AED'), ('PE', '🇵🇪', 'PEN'), ('PL', '🇵🇱', 'PLN'), ('PT', '🇵🇹', 'EUR'),
    ('RU', '🇷🇺', 'RUB'), ('SA', '🇸🇦', 'SAR'), ('SG', '🇸🇬', 'SGD'), ('US', '🇺🇸', 'USD'),
    ('TH', '🇹🇭', 'THB'), ('TW', '🇹🇼', 'TWD'), ('TR', '🇹🇷', 'TRY'), ('UY', '🇺🇾', 'UYU'),
    ('FI', '🇫🇮', 'EUR'), ('PH', '🇵🇭', 'PHP'), ('FR', '🇫🇷', 'EUR'), ('CL', '🇨🇱', 'CLP'),
    ('CH', '🇨🇭', 'CHF'), ('KR', '🇰🇷', 'KRW'), ('ZA', '🇿🇦', 'ZAR'), ('JP', '🇯🇵', 'JPY'),
]
CURRENCIES = list(dict.fromkeys(cur for _, _, cur in COUNTRIES))
AMOUNTS = ['100', '250', '500', '1000']
DEFAULT_MSG = 'Спасибо за покупку!\nВаш код App Store ({name}):\n{code}\n\nЕсли возникнут вопросы — напишите в этот чат.'
DENIED = 'Нет доступа. Войдите в PilotOK. Если пользователей несколько, задайте PILOTOK_OWNER_ID на сервере.'

# Временные состояния ввода владельца (в памяти, по user_id)
_STATE = {}


def active():
    from core.plugins import get_plugins
    return any(p._dir_name == PREFIX and p.enabled for p in get_plugins())


def access():
    from settings import Settings
    ids = {str(i) for i in Settings.get('config')['telegram']['bot']['signed_users']}
    owner = os.getenv('PILOTOK_OWNER_ID', '').strip()
    if not owner and len(ids) == 1:
        owner = next(iter(ids))
    return (owner if owner in ids else ''), ids


def load():
    try:
        data = json.loads(FILE.read_text(encoding='utf-8'))
        data.setdefault('bindings', {})
        data.setdefault('auto_confirm', True)
        data.setdefault('msg', DEFAULT_MSG)
        return data
    except FileNotFoundError:
        return {
            'enabled': False,
            'codes': {},
            'bindings': {},
            'issued': [],
            'seen': {},
            'msg': DEFAULT_MSG,
            'auto_confirm': True,
        }


@contextmanager
def edit():
    with LOCK:
        data = load()
        before = json.dumps(data, ensure_ascii=False)
        yield data
        if json.dumps(data, ensure_ascii=False) == before:
            return
        FILE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=FILE.parent, delete=False) as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(f.name, 0o600)
        os.replace(f.name, FILE)


def is_enabled():
    return active() and bool(load().get('enabled')) and bool(access()[0])


def match_key(item_name: str, data: dict):
    """Ищет привязанный товар или самый длинный подходящий ключ (1000inr раньше 100inr)."""
    text = item_name.casefold()
    compact = text.replace(' ', '')
    bindings = data.get('bindings', {})
    # Сначала проверяем явные привязки к товарам
    matched_bind = []
    for key, pattern in bindings.items():
        pat = str(pattern).strip().casefold()
        if pat and (pat in text or pat.replace(' ', '') in compact):
            matched_bind.append((len(pat), key))
    if matched_bind:
        return max(matched_bind)[1]
    # Затем проверяем сами ключи
    matched = []
    for k in data.get('codes', {}).keys():
        kc = k.casefold()
        if kc in text or kc.replace(' ', '') in compact:
            matched.append(k)
    return max(matched, key=len) if matched else None


def configure(d, raw: str):
    cmd, _, arg = raw.strip().partition(' ')
    cmd = cmd.casefold()
    arg = arg.strip()
    if cmd == 'on':
        d['enabled'] = True
        return 'Автовыдача включена.'
    if cmd == 'off':
        d['enabled'] = False
        return 'Автовыдача выключена.'
    if cmd == 'confirm' and arg.casefold() in ('on', 'off'):
        d['auto_confirm'] = arg.casefold() == 'on'
        return 'Автоподтверждение заказа: ' + ('включено.' if d['auto_confirm'] else 'выключено.')
    if cmd == 'msg' and arg:
        d['msg'] = arg[:1500]
        return 'Шаблон сообщения обновлён.'
    if cmd == 'bind' and arg:
        key, _, pattern = arg.partition(' ')
        if not key or not pattern.strip():
            raise ValueError
        d['bindings'][key.casefold()] = pattern.strip()
        return f'Товар «{pattern.strip()}» привязан к «{key.casefold()}».'
    if cmd == 'add' and arg:
        lines = [line.strip() for line in arg.splitlines() if line.strip()]
        head, _, rest = lines[0].partition(' ')
        key = head.strip().casefold()
        codes = []
        if rest.strip():
            codes.extend(c.strip() for c in rest.split() if c.strip())
        codes.extend(lines[1:])
        if not key or not codes:
            raise ValueError
        bucket = d['codes'].setdefault(key, [])
        added = 0
        for code in codes:
            if code not in bucket:
                bucket.append(code)
                added += 1
        return f'Добавлено кодов для «{key}»: {added} (всего в наличии: {len(bucket)}).'
    if cmd == 'clear' and arg:
        key = arg.casefold()
        if key not in d['codes']:
            raise KeyError(key)
        d['codes'][key] = []
        return f'Коды для «{key}» очищены.'
    if cmd == 'del' and arg:
        key = arg.casefold()
        if key not in d['codes']:
            raise KeyError(key)
        d['codes'].pop(key)
        d['bindings'].pop(key, None)
        return f'Позиция «{key}» удалена.'
    raise ValueError


def _btn(label, data):
    return Button(text=label, callback_data='appstore:' + data)


def screen_home(d):
    on = bool(d.get('enabled'))
    confirm = bool(d.get('auto_confirm', True))
    lines = [
        f'🍎 App Store Коды · v{VERSION}',
        f'Статус: {"● включено" if on else "○ выключено"}',
        f'Автозавершение заказа: {"ВКЛ" if confirm else "ВЫКЛ"}',
        '',
    ]
    if d['codes']:
        lines.append('Остатки по номиналам:')
        for k, vals in sorted(d['codes'].items()):
            bind = d.get('bindings', {}).get(k)
            extra = f' → товар «{bind}»' if bind else ''
            warn = ' ⚠️' if len(vals) < 3 else ''
            lines.append(f'• {k.upper()}: {len(vals)} шт.{warn}{extra}')
    else:
        lines.append('Коды пока не добавлены. Нажмите «Gift Card» ↓')
    kb = Keyboard(inline_keyboard=[
        [_btn('🎁 Gift Card (пополнить)', 'gift'), _btn('📜 История', 'history')],
        [_btn('✉️ Текст выдачи', 'msg_edit'), _btn('🧪 Тест выдачи', 'test_msg')],
        [_btn('💾 Экспорт (JSON)', 'export'), _btn('ℹ️ Что за плагин', 'about')],
        [_btn('Автозавершение: ' + ('ВКЛ' if confirm else 'ВЫКЛ'), 'confirm'), _btn('Выключить' if on else 'Включить', 'off' if on else 'on')],
        [Button(text='← К плагинам', callback_data='desk:plugins'), Button(text='🏠 Главное меню', callback_data='menu')],
    ])
    return '\n'.join(lines)[:3800], kb


def screen_gift(page: int = 0):
    per_page = 12
    total_pages = max(1, (len(COUNTRIES) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = COUNTRIES[page * per_page : (page + 1) * per_page]
    rows = []
    for i in range(0, len(chunk), 3):
        rows.append([_btn(f'{flag} {cur}', f'cur:{cur}') for _, flag, cur in chunk[i:i + 3]])
    nav = []
    if page > 0:
        nav.append(_btn('←', f'gift_page:{page - 1}'))
    nav.append(_btn(f'{page + 1}/{total_pages}', f'gift_page:{page}'))
    if page < total_pages - 1:
        nav.append(_btn('→', f'gift_page:{page + 1}'))
    rows.append(nav)
    rows.append([_btn('➕ Свой номинал/валюта', 'custom_key')])
    rows.append([_btn('← Назад', 'home')])
    kb = Keyboard(inline_keyboard=rows)
    return f'🎁 Gift Card — выберите страну/валюту ({page + 1}/{total_pages}):', kb


def screen_history(d: dict):
    items = d.get('issued', [])[-10:]
    if not items:
        text = '📜 История выдач\n\nПока ни одного кода не выдано.'
    else:
        lines = ['📜 Последние выдачи (до 10):', '']
        for it in reversed(items):
            t = str(it.get('time', ''))[-8:]
            lines.append(f'• [{t}] {it.get("key","").upper()} — @{it.get("user") or "?"} (#{it.get("deal_id")})')
        text = '\n'.join(lines)
    return text[:3800], Keyboard(inline_keyboard=[[_btn('← Назад', 'home')]])


def screen_amounts(cur: str, d: dict):
    rows = []
    for i in range(0, len(AMOUNTS), 2):
        pair = []
        for amt in AMOUNTS[i:i + 2]:
            key = f'{amt}{cur.lower()}'
            cnt = len(d['codes'].get(key, []))
            pair.append(_btn(f'{amt} {cur} ({cnt})', f'key:{key}'))
        rows.append(pair)
    rows.append([_btn('← К валютам', 'gift')])
    return f'🎁 App Store {cur} — выберите номинал:', Keyboard(inline_keyboard=rows)


def screen_key(key: str, d: dict):
    cnt = len(d['codes'].get(key, []))
    bind = d.get('bindings', {}).get(key, 'автопоиск по названию')
    text = (
        f'🎁 Позиция: {key.upper()}\n'
        f'В наличии: {cnt} шт.\n'
        f'Товар Playerok: {bind}\n\n'
        'Нажмите «➕ Пополнить сток», отправьте коды в чат и нажмите «✅ Подтвердить».'
    )
    kb = Keyboard(inline_keyboard=[
        [_btn('➕ Пополнить сток', f'draft:{key}')],
        [_btn('🔗 Привязать товар', f'bind:{key}'), _btn('🗑 Очистить сток', f'clear:{key}')],
        [_btn('← Назад', 'gift')],
    ])
    return text, kb


def screen_draft(st: dict):
    key = st['key']
    codes = st['codes']
    dups = st.get('dups', 0)
    extra = f'\nПропущено дублей: {dups}' if dups else ''
    text = (
        f'📥 Пополнение {key.upper()}\n'
        f'Просто отправляйте коды в этот чат (по одному или списком с новой строки).\n\n'
        f'В черновике: {len(codes)} кодов{extra}\n'
        'Когда закончите — нажмите «✅ Подтвердить».'
    )
    kb = Keyboard(inline_keyboard=[
        [_btn(f'✅ Подтвердить ({len(codes)})', 'draft_ok')],
        [_btn('❌ Отмена', 'draft_cancel')],
    ])
    return text, kb


def notify(text: str):
    from tgbot.telegrambot import get_telegram_bot, get_telegram_bot_loop
    owner, _ = access()
    loop, tg = get_telegram_bot_loop(), get_telegram_bot()
    if not owner or not tg or not loop or not loop.is_running():
        return False
    asyncio.run_coroutine_threadsafe(tg.bot.send_message(int(owner), text[:3900], parse_mode=None), loop)
    return True


@router.message(Command('appstore'))
async def command(message):
    if message.chat.type != 'private' or not active():
        return
    owner, _ = access()
    if not owner or str(message.from_user.id) != owner:
        return await message.answer(DENIED)
    args = message.text.split(maxsplit=1)
    if len(args) == 1:
        _STATE.pop(str(message.from_user.id), None)
        text, kb = screen_home(load())
        return await message.answer(text, reply_markup=kb, parse_mode=None)
    try:
        with edit() as d:
            result = configure(d, args[1])
    except (ValueError, KeyError):
        return await message.answer('Проверьте формат команды. Отправьте /appstore для меню.')
    text, kb = screen_home(load())
    await message.answer(result + '\n\n' + text, reply_markup=kb, parse_mode=None)


@router.message(F.text & ~F.text.startswith('/'))
async def state_input(message):
    """Принимает коды в черновик, привязку товара или шаблон сообщения."""
    if message.chat.type != 'private' or not active():
        return
    uid = str(message.from_user.id)
    st = _STATE.get(uid)
    if not st:
        return
    owner, _ = access()
    if not owner or uid != owner:
        return

    mode = st.get('mode')
    raw = (message.text or '').strip()
    if not raw:
        return

    if mode == 'draft':
        existing = set(load()['codes'].get(st['key'], []))
        added = 0
        for line in raw.splitlines():
            code = line.strip()
            if not code:
                continue
            if code in st['codes'] or code in existing:
                st['dups'] = st.get('dups', 0) + 1
            else:
                st['codes'].append(code)
                added += 1
        text, kb = screen_draft(st)
        await message.answer(f'Принято новых кодов: {added}\n\n{text}', reply_markup=kb, parse_mode=None)
    elif mode == 'bind':
        key = st['key']
        with edit() as d:
            d['bindings'][key] = raw[:120]
        _STATE.pop(uid, None)
        text, kb = screen_key(key, load())
        await message.answer(f'Товар привязан: «{raw[:120]}»\n\n{text}', reply_markup=kb, parse_mode=None)
    elif mode == 'msg':
        with edit() as d:
            d['msg'] = raw[:1500]
        _STATE.pop(uid, None)
        text, kb = screen_home(load())
        await message.answer('Текст выдачи обновлён.\n\n' + text, reply_markup=kb, parse_mode=None)
    elif mode == 'custom_key':
        key = raw.replace(' ', '').casefold()[:32]
        if not key:
            return
        with edit() as d:
            d['codes'].setdefault(key, [])
        _STATE.pop(uid, None)
        text, kb = screen_key(key, load())
        await message.answer(f'Создана позиция: {key.upper()}\n\n{text}', reply_markup=kb, parse_mode=None)


@router.callback_query(F.data.startswith('appstore:'))
async def callback(callback):
    msg = callback.message
    uid = str(callback.from_user.id)
    owner, _ = access()
    if not msg or msg.chat.type != 'private' or not owner or uid != owner or not active():
        return await callback.answer(DENIED, show_alert=True)
    action = callback.data.split(':', 1)[1]
    await callback.answer()

    if action in ('home', 'refresh'):
        _STATE.pop(uid, None)
        text, kb = screen_home(load())
    elif action == 'about':
        text = f'ℹ️ {NAME} · v{VERSION}\n\n{DESCRIPTION}'
        kb = Keyboard(inline_keyboard=[[_btn('← Назад', 'home')]])
    elif action == 'on':
        with edit() as d:
            d['enabled'] = True
        text, kb = screen_home(load())
    elif action == 'off':
        with edit() as d:
            d['enabled'] = False
        text, kb = screen_home(load())
    elif action == 'confirm':
        with edit() as d:
            d['auto_confirm'] = not bool(d.get('auto_confirm', True))
        text, kb = screen_home(load())
    elif action == 'gift':
        _STATE.pop(uid, None)
        text, kb = screen_gift(0)
    elif action == 'test_msg':
        d = load()
        tpl = d.get('msg') or DEFAULT_MSG
        sample = tpl.format(name='App Store 500 TRY', code='XXXX-YYYY-ZZZZ-TEST')
        text = '🧪 Тест выдачи (код НЕ списан, сообщение никому не отправлено):\n\n' + sample
        kb = Keyboard(inline_keyboard=[[_btn('← Назад', 'home')]])
    elif action == 'export':
        from aiogram.types import BufferedInputFile
        payload = json.dumps(load(), ensure_ascii=False, indent=2).encode('utf-8')
        doc = BufferedInputFile(payload, filename='appstore_backup.json')
        await msg.answer_document(doc, caption='💾 Бэкап App Store Коды (JSON)')
        text, kb = screen_home(load())
    elif action.startswith('gift_page:'):
        try:
            page = int(action.split(':', 1)[1])
        except ValueError:
            page = 0
        text, kb = screen_gift(page)
    elif action == 'history':
        _STATE.pop(uid, None)
        text, kb = screen_history(load())
    elif action == 'custom_key':
        _STATE[uid] = {'mode': 'custom_key'}
        text = '➕ Отправьте свой ключ позиции (например: `2000inr` или `50brl`):'
        kb = Keyboard(inline_keyboard=[[_btn('❌ Отмена', 'gift')]])
    elif action.startswith('cur:'):
        cur = action.split(':', 1)[1].upper()
        text, kb = screen_amounts(cur, load())
    elif action.startswith('key:'):
        key = action.split(':', 1)[1].casefold()
        text, kb = screen_key(key, load())
    elif action.startswith('clear:'):
        key = action.split(':', 1)[1].casefold()
        with edit() as d:
            d['codes'][key] = []
        text, kb = screen_key(key, load())
    elif action.startswith('draft:'):
        key = action.split(':', 1)[1].casefold()
        _STATE[uid] = {'mode': 'draft', 'key': key, 'codes': [], 'dups': 0}
        text, kb = screen_draft(_STATE[uid])
    elif action == 'draft_ok':
        st = _STATE.pop(uid, None)
        if st and st.get('mode') == 'draft' and st['codes']:
            key = st['key']
            with edit() as d:
                bucket = d['codes'].setdefault(key, [])
                for code in st['codes']:
                    if code not in bucket:
                        bucket.append(code)
            text, kb = screen_key(key, load())
            text = f'✅ Добавлено кодов в {key.upper()}: {len(st["codes"])}\n\n' + text
        else:
            text, kb = screen_home(load())
    elif action == 'draft_cancel':
        _STATE.pop(uid, None)
        text, kb = screen_home(load())
    elif action.startswith('bind:'):
        key = action.split(':', 1)[1].casefold()
        _STATE[uid] = {'mode': 'bind', 'key': key}
        text = f'🔗 Отправьте название или ключевое слово товара Playerok для {key.upper()}:'
        kb = Keyboard(inline_keyboard=[[_btn('❌ Отмена', f'key:{key}')]])
    elif action == 'msg_edit':
        _STATE[uid] = {'mode': 'msg'}
        cur_msg = load().get('msg') or DEFAULT_MSG
        text = f'✉️ Текущий текст выдачи:\n\n{cur_msg}\n\nОтправьте новый текст (переменные: {{name}}, {{code}}):'
        kb = Keyboard(inline_keyboard=[[_btn('❌ Отмена', 'home')]])
    else:
        text, kb = screen_home(load())

    if msg.text != text:
        await msg.edit_text(text, reply_markup=kb, parse_mode=None)


def _complete_deal(bot, deal_id):
    for attempt in range(3):
        try:
            bot.account.update_deal(deal_id, ItemDealStatuses.SENT)
            return True
        except Exception as e:
            LOG.warning('AppStore: попытка %s/3 завершить сделку %s не удалась: %s', attempt + 1, deal_id, e)
            time.sleep(2)
    return False


async def deal_event(bot, event):
    if not bot or not bot.is_connected or not bot.account or not event.deal or not event.deal.user:
        return
    if event.deal.user.id == bot.account.id or not is_enabled():
        return
    item_name = str(event.deal.item.name or '')
    deal_id = str(event.deal.id)
    code = None
    key = None
    remaining = 0
    msg_template = DEFAULT_MSG
    auto_confirm = True

    with edit() as d:
        if d['seen'].get(deal_id):
            return
        key = match_key(item_name, d)
        if not key:
            return
        bucket = d['codes'].get(key, [])
        if not bucket:
            d['seen'][deal_id] = 'empty'
            notify(f'⚠️ Заказ #{deal_id} ({item_name}): коды для «{key.upper()}» закончились! Выдайте вручную.')
            return
        code = bucket.pop(0)
        remaining = len(bucket)
        msg_template = d.get('msg') or DEFAULT_MSG
        auto_confirm = bool(d.get('auto_confirm', True))
        d['seen'][deal_id] = key
        d['issued'].append({
            'deal_id': deal_id,
            'key': key,
            'item': item_name,
            'user': getattr(event.deal.user, 'username', ''),
            'time': datetime.now().isoformat(timespec='seconds'),
        })
        if len(d['issued']) > 500:
            d['issued'] = d['issued'][-500:]

    text = msg_template.replace('{name}', item_name).replace('{code}', code)
    try:
        await asyncio.to_thread(bot.send_message, event.chat.id, text)
    except Exception:
        LOG.exception('AppStore: не удалось отправить код по сделке %s, возвращаем код в базу', deal_id)
        with edit() as d:
            d['codes'].setdefault(key, []).insert(0, code)
            d['seen'].pop(deal_id, None)
        notify(f'❌ Ошибка отправки кода по заказу #{deal_id} ({item_name}). Код возвращён в остаток.')
        return

    confirmed = False
    if auto_confirm:
        confirmed = await asyncio.to_thread(_complete_deal, bot, event.deal.id)

    status = 'заказ завершён ✅' if confirmed else ('автозавершение выкл.' if not auto_confirm else 'не удалось завершить заказ ⚠️')
    warn = '\n⚠️ Мало кодов в остатке!' if remaining <= 2 else ''
    notify(f'🍎 Выдан код «{key.upper()}» по заказу #{deal_id} ({item_name}).\nСтатус: {status}\nОсталось: {remaining} шт.{warn}')


TELEGRAM_BOT_ROUTERS = [router]
PLAYEROK_EVENT_HANDLERS = {EventTypes.NEW_DEAL: [deal_event]}
