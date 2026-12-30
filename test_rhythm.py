import os
os.environ.setdefault("OPENAI_API_KEY","test-key-not-real")
import unittest
from datetime import datetime,timezone
from time import monotonic
from types import SimpleNamespace as N
from unittest.mock import AsyncMock,patch
from telegram import Update,Message,Chat,User,BusinessConnection,BusinessBotRights
from pilot import Pilot
from rhythm import NudgeTracker,parse_reply,send_bubbles,RIGA,emoji_only

OWNER=501
PRIMARY=502
SECONDARY=503
OUTSIDE=504
C=BusinessConnection("abc",User(OWNER,"Owner",False),OWNER,datetime.now(timezone.utc),True,BusinessBotRights(can_reply=True))
KEY=("abc",PRIMARY)
def event(i,text,sender=PRIMARY,chat=PRIMARY):
    return Update(i,business_message=Message(i,datetime.now(timezone.utc),Chat(chat,"private"),from_user=User(sender,"Tester",False),text=text,business_connection_id="abc"))

class TestRhythm(unittest.IsolatedAsyncioTestCase):
    def test_parse_bubbles(self):
        self.assertEqual(parse_reply("Ага ||| Ну а ты как? [[FOLLOWUP]]"),(["Ага","Ну а ты как?"],True))
        self.assertEqual(parse_reply("x|||y|||z|||w")[0],["x","y","z w"])
        self.assertEqual(parse_reply("Нормально.")[0],["Нормально."])

    def test_contextual_emoji_reminder(self):
        bubbles,wants=parse_reply("Ого ||| Ты серьёзно? [[FOLLOWUP:🫶]]")
        self.assertEqual(wants,"🫶")
        self.assertTrue(emoji_only("👩‍🔧"));self.assertTrue(emoji_only("🇱🇻"))
        self.assertFalse(emoji_only("spam"))
        self.assertFalse(parse_reply("Test? [[FOLLOWUP:spam]]")[1])
        self.assertEqual(parse_reply("Ты где? [[FOLLOWUP:GIF_wave]]")[1],"[[GIF:wave]]")
        n=NudgeTracker();n.arm(KEY,"Привет",bubbles,wants,now=0)
        due=list(n.due(now=1600,local=datetime(2026,12,30,20,0,tzinfo=RIGA)))
        self.assertEqual(due[0][1],"🫶")

    def test_default_timer_after_statement_and_no_marker(self):
        n=NudgeTracker()
        bubbles,wants=parse_reply("Ну вот это уже интереснее 🙂")
        self.assertTrue(wants)
        n.arm(KEY,"Расскажи смешную историю",bubbles,wants,now=100)
        local=datetime(2026,12,30,19,0,tzinfo=RIGA)
        self.assertFalse(list(n.due(now=1599,local=local)))
        self.assertEqual(len(list(n.due(now=1600,local=local))),1)
        self.assertFalse(list(n.due(now=1660,local=local)))

    def test_default_suppression_and_context(self):
        n=NudgeTracker()
        for incoming,reply in [("Привет","[[NO_FOLLOWUP]] Доброй ночи!"),("Не пиши мне","Окей"),("Оплата счета","Уточню"),("Привет","Пока!"),("Нет","Хорошо")]:
            bubbles,wants=parse_reply(reply)
            n.arm(KEY,incoming,bubbles,wants,now=0)
            self.assertFalse(n.pending)
        for incoming,reply in [("Спасибо за фото, классно!","Вот это кадр"),("Привет","Что делаешь пока дома?")]:
            bubbles,wants=parse_reply(reply)
            n.arm(KEY,incoming,bubbles,wants,now=0)
            self.assertTrue(n.pending)
        self.assertEqual(parse_reply("[[NO_FOLLOWUP]] Окей."),(["Окей."],False))
        n.arm(KEY,"Привет",["[[REACT:👍]]"],True,now=0)
        self.assertFalse(n.pending)

    async def test_default_business_reply_starts_timer(self):
        p=Pilot(OWNER,N(answer=AsyncMock(return_value="Ага, классно"),count=0))
        p.fixed_chat_id=PRIMARY;p.extra_chat_id=SECONDARY;p.informed=True;p.enabled=True
        b=N(get_business_connection=AsyncMock(return_value=C),send_message=AsyncMock())
        ctx=N(bot=b)
        await p.handle_update(event(1,"Привет"),ctx)
        self.assertIn(KEY,p.nudges.pending)
        deadline,armed,_=p.nudges.pending[KEY]
        self.assertEqual(deadline-armed,1500)
        await p.handle_update(event(2,"Пишу сам",OWNER,PRIMARY),ctx)
        self.assertFalse(p.nudges.pending)

    async def test_bubbles_sent_separately(self):
        send=AsyncMock()
        with patch("rhythm.asyncio.sleep",AsyncMock()):
            await send_bubbles(send,["Первое","Второе","Третье"])
            self.assertEqual([c.args[0] for c in send.await_args_list],["Первое","Второе","Третье"])

    def test_times_one_shot_and_daily_cap(self):
        n=NudgeTracker()
        local=datetime(2026,12,30,1,30,tzinfo=RIGA)
        n.arm(KEY,"Привет",["Ты как?"],True,now=0)
        self.assertFalse(list(n.due(now=800,local=local)))
        items=list(n.due(now=1600,local=local));self.assertEqual(len(items),1)
        self.assertTrue(n.current(KEY,items[0][2])); self.assertFalse(list(n.due(now=1700,local=local)))
        n.cancel(KEY); self.assertFalse(n.current(KEY,items[0][2]))
        n.arm(KEY,"Привет",["Ты как?"],True,now=2000)
        self.assertEqual(len(list(n.due(now=3600,local=local))),1)
        n.arm(KEY,"Привет",["Ты как?"],True,now=4000)
        self.assertFalse(list(n.due(now=5600,local=local))) # 2/day max

    def test_quiet_hours_and_goodbye(self):
        n=NudgeTracker()
        n.arm(KEY,"Привет",["Ты как?"],True,now=0)
        self.assertFalse(list(n.due(now=1600,local=datetime(2026,12,30,2,0,tzinfo=RIGA))))
        n.arm(KEY,"Спасибо, до завтра!",["Ты как?"],True,now=0)
        self.assertFalse(n.pending)
        n.arm(KEY,"Привет",["Пока!"],True,now=0)
        self.assertFalse(n.pending)
        n.arm(KEY,"Привет",["Ты как?"],True,now=0);n.clear()
        self.assertFalse(n.pending)

    async def test_business_two_chats_and_no_dropped_turn(self):
        p=Pilot(OWNER,N(answer=AsyncMock(return_value="Ага ||| Ты как? [[FOLLOWUP]]"),count=0))
        p.fixed_chat_id=PRIMARY;p.extra_chat_id=SECONDARY;p.informed=True;p.enabled=True
        b=N(get_business_connection=AsyncMock(return_value=C),send_message=AsyncMock())
        ctx=N(bot=b)
        with patch("rhythm.asyncio.sleep",AsyncMock()):
            await p.handle_update(event(1,"Привет"),ctx)
            await p.handle_update(event(2,"Ты здесь?"),ctx)
            await p.handle_update(event(3,"Привет",SECONDARY,SECONDARY),ctx)
            await p.handle_update(event(4,"Чужой чат",OUTSIDE,OUTSIDE),ctx)
        self.assertEqual(p.ai.answer.await_count,3)
        self.assertEqual(b.send_message.await_count,6)
        self.assertEqual(set(p.nudges.pending),{("abc",PRIMARY),("abc",SECONDARY)})
        await p.handle_update(event(5,"Пишу сам",OWNER,PRIMARY),ctx)
        self.assertNotIn(KEY,p.nudges.pending)
        await p.handle_update(event(6,"не пиши мне больше",SECONDARY,SECONDARY),ctx)
        self.assertFalse(p.nudges.pending)

    async def test_nudge_only_approved_and_enabled(self):
        p=Pilot(OWNER,N(answer=AsyncMock(),count=0))
        p.fixed_chat_id=PRIMARY;p.extra_chat_id=SECONDARY;p.informed=True;p.enabled=True
        b=N(get_business_connection=AsyncMock(return_value=C),send_message=AsyncMock())
        ctx=N(bot=b);now=monotonic()
        for peer in (PRIMARY,SECONDARY,OUTSIDE):
            k=("abc",peer)
            p.allowed.add(k);p.consented.add(k);p.nudges.arm(k,"Привет",["Как ты?"],True,now=now-1700)
        with patch("rhythm.datetime") as dt:
            dt.now.return_value=datetime(2026,12,30,18,0,tzinfo=RIGA)
            await p.send_due_nudges(ctx)
        self.assertEqual({c.kwargs["chat_id"] for c in b.send_message.await_args_list},{PRIMARY,SECONDARY})
        self.assertEqual(b.send_message.await_count,2)
        await p.send_due_nudges(ctx)
        self.assertEqual(b.send_message.await_count,2)
        p.enabled=False
        p.nudges.arm(KEY,"Привет",["Как ты?"],True,now=now-1700)
        await p.send_due_nudges(ctx)
        self.assertFalse(p.nudges.pending)

if __name__=="__main__":
    unittest.main()
