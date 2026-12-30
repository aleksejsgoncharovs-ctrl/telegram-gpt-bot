import os
os.environ.setdefault("OPENAI_API_KEY","test-key-not-real")
os.environ.setdefault("TELEGRAM_BOT_TOKEN","123456:test-token-not-real")
import unittest
from unittest.mock import AsyncMock
from types import SimpleNamespace as N
from datetime import datetime,timezone
from telegram import Update, Message, Chat, User, BusinessConnection, BusinessBotRights
from pilot import Pilot,AI,PERSONA,INVITE,MAX_PER_DAY

OWNER=501
OTHER=502
C=BusinessConnection("abc",User(OWNER,"Owner",False),OWNER,datetime.now(timezone.utc),True,BusinessBotRights(can_reply=True))

def event(i, text, sender=OTHER, connection="abc", chat=OTHER):
    return Update(i,business_message=Message(i,datetime.now(timezone.utc),Chat(chat,"private"),from_user=User(sender,"Tester",False),text=text,business_connection_id=connection))

class TestPilot(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ai=N(answer=AsyncMock(return_value="Тестовый ответ"),actual_model="mock",count=0)
        self.bot=N(get_business_connection=AsyncMock(return_value=C),send_message=AsyncMock())
        self.ctx=N(bot=self.bot)
        self.p=Pilot(OWNER,self.ai)
    async def test_authorize_consent_reply_and_stop(self):
        await self.p.handle_update(event(1,"Привет"),self.ctx)
        self.ai.answer.assert_not_awaited(); self.bot.send_message.assert_not_awaited()
        k=("abc",OTHER)
        self.assertIn(k,self.p.discovered)
        self.p.allowed.add(k); self.p.enabled=True
        await self.p.handle_update(event(2,"Привет"),self.ctx)
        self.assertEqual(self.bot.send_message.await_args.kwargs["text"],INVITE)
        self.ai.answer.assert_not_awaited()
        await self.p.handle_update(event(3,"ДА, 18+"),self.ctx)
        self.assertIn(k,self.p.consented)
        await self.p.handle_update(event(4,"Как дела?"),self.ctx)
        self.ai.answer.assert_awaited_once()
        self.assertEqual(self.bot.send_message.await_args.kwargs["business_connection_id"],"abc")
        self.assertEqual(self.bot.send_message.await_args.kwargs["text"], "Тестовый ответ")
        await self.p.handle_update(event(4,"Как дела?"),self.ctx)
        self.ai.answer.assert_awaited_once()
        await self.p.handle_update(event(5,"СТОП БОТ"),self.ctx)
        self.assertNotIn(k,self.p.allowed); self.assertNotIn(k,self.p.history)
        await self.p.handle_update(event(6,"Ты здесь?"),self.ctx)
        self.ai.answer.assert_awaited_once()
    async def test_informed_fixed_chat_no_intro_and_optout(self):
        self.p.fixed_chat_id=OTHER
        self.p.informed=True
        self.p.enabled=True
        await self.p.handle_update(event(1,"Новый текст"),self.ctx)
        self.ai.answer.assert_awaited_once()
        self.assertEqual(self.bot.send_message.await_args.kwargs["text"],"Тестовый ответ")
        await self.p.handle_update(event(2,"Другая переписка",sender=503,chat=503),self.ctx)
        self.ai.answer.assert_awaited_once()
        await self.p.handle_update(event(3,"СТОП БОТ"),self.ctx)
        await self.p.handle_update(event(4,"Привет снова"),self.ctx)
        self.ai.answer.assert_awaited_once()
        self.assertIn(OTHER,self.p.blocked)
    async def test_two_fixed_chats_separate_histories_and_optout(self):
        self.p.fixed_chat_id=OTHER
        self.p.extra_chat_id=503
        self.p.informed=True
        self.p.enabled=True
        await self.p.handle_update(event(1,"Первый чат"),self.ctx)
        await self.p.handle_update(event(2,"Второй чат",sender=503,chat=503),self.ctx)
        self.assertEqual(self.ai.answer.await_count,2)
        self.assertEqual(self.bot.send_message.await_args.kwargs["chat_id"],503)
        self.assertEqual(self.ai.answer.await_args.args[1][0]["content"],"Второй чат")
        self.assertNotIn("Первый чат",str(self.p.get_hist(("abc",503))))
        await self.p.handle_update(event(3,"Третий чат",sender=504,chat=504),self.ctx)
        self.assertEqual(self.ai.answer.await_count,2)
        await self.p.handle_update(event(4,"СТОП БОТ",sender=503,chat=503),self.ctx)
        await self.p.handle_update(event(5,"Снова",sender=503,chat=503),self.ctx)
        self.assertEqual(self.ai.answer.await_count,2)
        self.assertIn(503,self.p.blocked)
        self.assertNotIn(OTHER,self.p.blocked)
        self.assertNotIn(("abc",503),self.p.history)
        self.assertIn(("abc",OTHER),self.p.history)

    async def test_other_account_owner_and_no_permission(self):
        self.bot.get_business_connection.return_value=BusinessConnection("abc",User(888,"other",False),888,datetime.now(timezone.utc),True,BusinessBotRights(can_reply=True))
        self.p.enabled=True; self.p.allowed.add(("abc",OTHER))
        await self.p.handle_update(event(1,"hello"),self.ctx)
        self.bot.send_message.assert_not_awaited()
        self.ai.answer.assert_not_awaited()
    async def test_no_outgoing_or_other_chat(self):
        self.p.enabled=True; self.p.allowed.add(("abc",OTHER));self.p.consented.add(("abc",OTHER))
        await self.p.handle_update(event(1,"owner manual",sender=OWNER),self.ctx)
        await self.p.handle_update(event(2,"other",sender=503,chat=503),self.ctx)
        self.ai.answer.assert_not_awaited();self.bot.send_message.assert_not_awaited()
    async def test_paused(self):
        self.p.allowed.add(("abc",OTHER));self.p.consented.add(("abc",OTHER))
        await self.p.handle_update(event(1,"other"),self.ctx)
        self.ai.answer.assert_not_awaited()
    async def test_disconnect_clears(self):
        k=("abc",OTHER)
        self.p.discovered[k]="Tester";self.p.allowed.add(k);self.p.consented.add(k);self.p.remember(k,"user","secret")
        c=BusinessConnection("abc",C.user,OWNER,datetime.now(timezone.utc),False,BusinessBotRights(can_reply=False))
        await self.p.handle_update(Update(8,business_connection=c),self.ctx)
        self.assertFalse(self.p.history);self.assertFalse(self.p.allowed)
    async def test_owner_only_commands(self):
        chat=N(type="private")
        reply=AsyncMock()
        unauthorized=N(message=N(chat=chat,from_user=N(id=999),text="/resume",reply_text=reply))
        await self.p.control(unauthorized,N(args=[]))
        self.assertFalse(self.p.enabled)
        reply.assert_not_awaited()
        allowed=N(message=N(chat=chat,from_user=N(id=OWNER),text="/resume",reply_text=reply))
        await self.p.control(allowed,N(args=[]))
        self.assertTrue(self.p.enabled)
        reply.assert_awaited_once()

    async def test_expired_history_removed(self):
        self.p.history[("abc",OTHER)]=(__import__("time").monotonic()-3601,[])
        await self.p.expire_history(N())
        self.assertFalse(self.p.history)
    async def test_modern_api_payload(self):
        client=N(responses=N(create=AsyncMock(return_value=N(model="gpt-6.3-astra",output_text="ok"))))
        ai=AI(client)
        self.assertEqual(await ai.answer(PERSONA,[{"role":"user","content":"Test"}]),"ok")
        self.assertFalse(client.responses.create.await_args.kwargs["store"])
        self.assertEqual(client.responses.create.await_args.kwargs["model"],"gpt-6.3-astra")
        ai.count=MAX_PER_DAY
        self.assertEqual(await ai.answer(PERSONA,[]),"")
        client.responses.create.assert_awaited_once()
if __name__=="__main__":
    unittest.main()
