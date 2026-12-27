import tempfile,sys,asyncio,json
from pathlib import Path
from types import SimpleNamespace as Obj
from datetime import datetime
from unittest.mock import Mock
from unittest import IsolatedAsyncioTestCase,main
sys.path.insert(0,'.')
sys.modules['playerokapi.listener.events']=Obj(EventTypes=Obj(NEW_DEAL=1,NEW_MESSAGE=2,NEW_REVIEW=3))
from plugins import sellerdesk as d
class Tests(IsolatedAsyncioTestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  d.ROOT=Path(tmp.name);d.FILE=d.ROOT/'storage/plugins/sellerdesk/state.json';d.active=lambda:True;d.access=lambda:('1',{'1','2'});d.notify=Mock()
  self.b=Obj(account=Obj(id=1,system_chat_id='s',support_chat_id='h'),is_connected=True,send_message=Mock(),_auto_response_config=lambda k:None)
  u=Obj(username='buyer',id=2);self.e=Obj(message=Obj(user=u,text='test'),chat=Obj(id='c'),deal=Obj(user=u,id='a',item=Obj(name='Box')))
 def config(self,*options):
  with d.edit() as x:
   x['on']=list(d.NAMES)
   for opt in options:d.configure(x,opt,'owner')
 def test_defaults(self):
  self.assertEqual(d.load()['on'],[]);self.assertEqual(d.role(2,d.load()),None)
 def test_roles(self):
  self.config('role 2 viewer');self.assertEqual(d.role(2,d.load()),'viewer');self.assertRaises(ValueError,d.configure,d.load(),'stock 1 Box','viewer');self.assertRaises(ValueError,d.configure,d.load(),'role 2 editor','editor');self.assertEqual(len(d.screen(d.load(),'viewer')[1].inline_keyboard[0]),2)
 async def test_stock(self):
  self.config('stock 3 Box');await d.deal_event(self.b,self.e);await d.deal_event(self.b,self.e);self.assertEqual(d.load()['stock']['box'],2);d.notify.assert_called_once()
 async def test_review(self):
  self.config('thanks Спасибо');await d.review_event(self.b,self.e);await d.review_event(self.b,self.e);self.b.send_message.assert_called_once_with('c','Спасибо')
 async def test_promo(self):
  self.config('promo abc 15');self.e.message.text='!промо ABC';await d.message_event(self.b,self.e);await d.message_event(self.b,self.e);self.b.send_message.assert_called_once();d.notify.assert_called_once()
 def test_spam(self):
  self.config();self.assertFalse(d.ignore_message(self.b,self.e));self.assertTrue(d.ignore_message(self.b,self.e));self.config('block buyer');self.e.message.text='hi';self.assertTrue(d.ignore_message(self.b,self.e))
 async def test_timer(self):
  self.config('remind 12:34 Привет');now=datetime(2026,1,2,12,34);await d.tick(now);await d.tick(now);d.notify.assert_called_once_with('Привет')
 def test_backup(self):
  self.config();sys.modules['paths']=Obj(BOT_SETTINGS_DIR=str(d.ROOT/'settings'),STORAGE_DIR=str(d.ROOT/'storage'))
  for _ in range(9):d.backup()
  items=list((d.ROOT/'storage/desk-backups').glob('*.json'));self.assertEqual(len(items),7);self.assertIn('state.json',items[0].read_text())
 async def test_ai(self):
  self.config('faq test | yes');d.choose=lambda qs,t:qs[0];await d.message_event(self.b,self.e);await d.message_event(self.b,self.e);self.b.send_message.assert_called_once_with('c','yes')
 def test_stop(self):
  self.config();self.assertTrue(d.stop_all());self.assertFalse(d.enabled('ai'))
 def test_stats(self):
  self.config('cost 10');sys.modules['plbot.stats']=Obj(get_stats=lambda:Obj(sales_month_sum=100,refund_month_sum=25,raises_month_sum=5));self.assertIn('60.00',d.report(d.load()))
 def test_appstore_countries(self):
  from plugins import appstore as a
  self.assertEqual(len(a.COUNTRIES),48)
 def test_emoji_styles(self):
  from tgbot.templates import premium_emoji as pe
  for name in ('NewsEmoji','tgmacicons','TgAndroidIcons','iconemoji1','GiftNews_icons'):
   self.assertIn(name,pe.STYLE_PACKS)
  self.assertEqual(pe.set_style('tgmacicons'),'tgmacicons')
  self.assertEqual(pe.get_style(),'tgmacicons')
 def test_ai_helper_prompt_default(self):
  from plugins import ai_helper as ai
  self.assertIn('system_prompt',ai.load())
if __name__=='__main__':main()
