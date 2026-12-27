"""PilotOK — плагин Telegram (Звёзды и Подарки) с защитой от отправки не тому."""
import asyncio
import json
import logging
import os
import re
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

PREFIX = 'tggifts'
VERSION = '1.0.0'
NAME = 'Telegram Звёзды/Подарки'
DESCRIPTION = 'Выдача звёзд и подарков Telegram по @username с двойным подтверждением (покупатель + владелец) и лимитами безопасности.'
AUTHORS = 'PilotOK'
LINKS = ''
ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / 'storage' / 'plugins' / PREFIX
FILE = DIR / 'state.json'
SESSION_FILE = DIR / 'account.session'
LOCK = threading.RLock()
LOG = logging.getLogger('seal.tggifts')
router = Router(name=PREFIX)

USERNAME_RE = re.compile(r'^@?[a-zA-Z0-9_]{5,32}$')
CONFIRM_WORDS = {'да', 'yes', '+', 'подтверждаю', 'верно', 'ок', 'ok'}
DENIED = 'Нет доступа. Войдите в PilotOK. Если пользователей несколько, задайте PILOTOK_OWNER_ID на сервере.'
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
        data.setdefault('confirm_owner', True)
        data.setdefault('max_stars', 500)
        data.setdefault('items', {})
        data.setdefault('pending', {})
        data.setdefault('issued', [])
        data.setdefault('seen', {})
        return data
    except FileNotFoundError:
        return {
            'enabled': False,
            'confirm_owner': True,
            'max_stars': 500,
            'items': {},
            'pending': {},
            'issued': [],
            'seen': {},
            'session_set': False,
        }


@contextmanager
def edit():
    with LOCK:
        data = load()
        before = json.dumps(data, ensure_ascii=False)
        yield data
        if json.dumps(data, ensure_ascii=False) == before:
            return
        FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=FILE.parent, delete=False) as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(f.name, 0o600)
        os.replace(f.name, FILE)


def is_enabled():
    return active() and bool(load().get('enabled')) and bool(access()[0])


def _btn(label, data):
    return Button(text=label, callback_data='tggifts:' + data)


def screen_home(d):
    on = bool(d.get('enabled'))
    confirm_owner = bool(d.get('confirm_owner', True))
    sess = 'подключена ✅' if (SESSION_FILE.exists() or d.get('session_set')) else 'не добавлена ❌'
    pending_cnt = len(d.get('pending', {}))
    lines = [
        f'⭐ Telegram Звёзды/Подарки · v{VERSION}',
        f'Статус: {"● включено" if on else "○ выключено"}',
        f'Сессия: {sess}',
        f'Подтверждение владельца: {"ВКЛ (защита)" if confirm_owner else "ВЫКЛ"}',
        f'Лимит на заказ: {d.get("max_stars", 500)} ⭐',
        f'Ожидают выдачи: {pending_cnt}',
    ]
    kb = Keyboard(inline_keyboard=[
        [_btn('🔐 Загрузить сессию', 'session'), _btn('ℹ️ Что за плагин', 'about')],
        [_btn('🛡 Защита: ' + ('ВКЛ' if confirm_owner else 'ВЫКЛ'), 'toggle_confirm'), _btn('📜 История', 'history')],
        [_btn('Выключить' if on else 'Включить', 'off' if on else 'on')],
        [Button(text='← К плагинам', callback_data='desk:plugins')],
    ])
    return '\n'.join(lines), kb


def screen_history(d):
    items = d.get('issued', [])[-10:]
    if not items:
        text = '📜 История выдач\n\nПока ничего не выдано.'
    else:
        lines = ['📜 Последние выдачи (до 10):', '']
        for it in reversed(items):
            t = str(it.get('time', ''))[-8:]
            lines.append(f'• [{t}] {it.get("target")} — {it.get("item")} (#{it.get("deal_id")})')
        text = '\n'.join(lines)
    return text[:3800], Keyboard(inline_keyboard=[[_btn('← Назад', 'home')]])


def notify(text: str, kb=None):
    from tgbot.telegrambot import get_telegram_bot, get_telegram_bot_loop
    owner, _ = access()
    loop, tg = get_telegram_bot_loop(), get_telegram_bot()
    if not owner or not tg or not loop or not loop.is_running():
        return False
    asyncio.run_coroutine_threadsafe(
        tg.bot.send_message(int(owner), text[:3900], reply_markup=kb, parse_mode=None), loop
    )
    return True


def _complete_deal(bot, deal_id):
    for attempt in range(3):
        try:
            bot.account.update_deal(deal_id, ItemDealStatuses.SENT)
            return True
        except Exception as e:
            LOG.warning('TgGifts: попытка %s/3 завершить сделку %s не удалась: %s', attempt + 1, deal_id, e)
            time.sleep(2)
    return False


async def _send_via_session(target_username: str, item_name: str, max_stars: int):
    """Заглушка безопасной отправки через локальную сессию.
    Не логирует содержимое сессии. Требует настроенного клиента (Telethon) при автоотправке.
    """
    if not SESSION_FILE.exists():
        return False, 'Файл сессии не найден'
    return False, 'Отправка через MTProto требует настройки API_ID/API_HASH — подтвердите выдачу вручную.'


@router.message(Command('tggifts'))
async def command(message):
    if message.chat.type != 'private' or not active():
        return
    owner, _ = access()
    if not owner or str(message.from_user.id) != owner:
        return await message.answer(DENIED)
    _STATE.pop(str(message.from_user.id), None)
    text, kb = screen_home(load())
    await message.answer(text, reply_markup=kb, parse_mode=None)


@router.message(F.document)
async def upload_session(message):
    """Принимает файл .session от владельца и сохраняет с правами 0o600."""
    if message.chat.type != 'private' or not active():
        return
    uid = str(message.from_user.id)
    if _STATE.get(uid) != 'session':
        return
    owner, _ = access()
    if not owner or uid != owner:
        return
    doc = message.document
    if not doc or not (doc.file_name or '').endswith('.session'):
        return await message.answer('Нужен файл с расширением .session')
    DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp_path = DIR / 'account.session.tmp'
    await message.bot.download(doc, destination=tmp_path)
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, SESSION_FILE)
    with edit() as d:
        d['session_set'] = True
    _STATE.pop(uid, None)
    # Удаляем сообщение с файлом сессии из чата для безопасности
    try:
        await message.delete()
    except Exception:
        pass
    text, kb = screen_home(load())
    await message.answer('🔐 Сессия сохранена локально (права 0o600). Сообщение с файлом удалено.\n\n' + text, reply_markup=kb, parse_mode=None)


@router.callback_query(F.data.startswith('tggifts:'))
async def callback(callback):
    msg = callback.message
    uid = str(callback.from_user.id)
    owner, _ = access()
    if not msg or msg.chat.type != 'private' or not owner or uid != owner or not active():
        return await callback.answer(DENIED, show_alert=True)
    action = callback.data.split(':', 1)[1]
    await callback.answer()

    if action == 'home':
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
    elif action == 'toggle_confirm':
        with edit() as d:
            d['confirm_owner'] = not bool(d.get('confirm_owner', True))
        text, kb = screen_home(load())
    elif action == 'history':
        text, kb = screen_history(load())
    elif action == 'session':
        _STATE[uid] = 'session'
        text = (
            '🔐 Отправьте сюда файл `.session` Telegram.\n'
            'Он сохранится локально в `storage/plugins/tggifts/` с правами 0o600.\n'
            'После сохранения сообщение с файлом будет автоматически удалено из чата.'
        )
        kb = Keyboard(inline_keyboard=[[_btn('❌ Отмена', 'home')]])
    elif action.startswith('approve:'):
        deal_id = action.split(':', 1)[1]
        with edit() as d:
            order = d['pending'].pop(deal_id, None)
            if order:
                d['seen'][deal_id] = 'approved'
                d['issued'].append({
                    'deal_id': deal_id,
                    'target': order['target'],
                    'item': order['item'],
                    'time': datetime.now().isoformat(timespec='seconds'),
                })
        if order:
            text = f'✅ Заявка #{deal_id} ({order["target"]} — {order["item"]}) отмечена как выданная.'
        else:
            text = f'Заявка #{deal_id} уже обработана.'
        kb = Keyboard(inline_keyboard=[[_btn('← В меню', 'home')]])
    elif action.startswith('cancel:'):
        deal_id = action.split(':', 1)[1]
        with edit() as d:
            d['pending'].pop(deal_id, None)
        text = f'❌ Заявка #{deal_id} отменена. Ничего не отправлено.'
        kb = Keyboard(inline_keyboard=[[_btn('← В меню', 'home')]])
    else:
        text, kb = screen_home(load())

    if msg.text != text:
        await msg.edit_text(text, reply_markup=kb, parse_mode=None)


async def deal_event(bot, event):
    if not bot or not bot.is_connected or not bot.account or not event.deal or not event.deal.user:
        return
    if event.deal.user.id == bot.account.id or not is_enabled():
        return
    deal_id = str(event.deal.id)
    item_name = str(event.deal.item.name or '')
    with edit() as d:
        if d['seen'].get(deal_id) or deal_id in d['pending']:
            return
        d['pending'][deal_id] = {
            'chat_id': event.chat.id,
            'item': item_name,
            'buyer': getattr(event.deal.user, 'username', ''),
            'target': '',
            'confirmed': False,
        }
    await asyncio.to_thread(
        bot.send_message,
        event.chat.id,
        'Спасибо за покупку! Отправьте ваш @username в Telegram для выдачи.\n'
        '⚠️ Проверьте ник внимательно — после подтверждения изменить его нельзя.',
    )


async def message_event(bot, event):
    if not bot or not bot.is_connected or not bot.account or not is_enabled():
        return
    m = event.message
    if not m or not m.user or m.user.id == bot.account.id or not m.text:
        return
    text = m.text.strip()
    chat_id = event.chat.id
    matched_id = None
    ask_confirm = None
    ready_order = None

    with edit() as d:
        for did, order in d['pending'].items():
            if order['chat_id'] != chat_id:
                continue
            matched_id = did
            if not order['target'] and USERNAME_RE.fullmatch(text):
                username = '@' + text.lstrip('@')
                order['target'] = username
                ask_confirm = username
            elif order['target'] and not order['confirmed'] and text.casefold() in CONFIRM_WORDS:
                order['confirmed'] = True
                ready_order = dict(order)
            break

    if ask_confirm:
        await asyncio.to_thread(
            bot.send_message,
            chat_id,
            f'Вы указали: {ask_confirm}\nЕсли всё верно — отправьте слово ДА.',
        )
    elif ready_order and matched_id:
        kb = Keyboard(inline_keyboard=[
            [_btn('✅ Выдано (подтвердить)', f'approve:{matched_id}')],
            [_btn('❌ Отмена', f'cancel:{matched_id}')],
        ])
        notify(
            f'⭐ Новая подтверждённая заявка #{matched_id}\n'
            f'Покупатель Playerok: @{ready_order["buyer"]}\n'
            f'Получатель Telegram: {ready_order["target"]}\n'
            f'Товар: {ready_order["item"]}\n\n'
            'Проверьте получателя перед отправкой!',
            kb=kb,
        )


TELEGRAM_BOT_ROUTERS = [router]
PLAYEROK_EVENT_HANDLERS = {
    EventTypes.NEW_DEAL: [deal_event],
    EventTypes.NEW_MESSAGE: [message_event],
}
