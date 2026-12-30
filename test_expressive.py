import unittest
from types import SimpleNamespace as N
from unittest.mock import AsyncMock,patch
from telegram.error import BadRequest
from expressive import Expressive,reaction_gif,MARKER

class TestExpressive(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.e=Expressive()
        self.b=N(send_message=AsyncMock(),send_sticker=AsyncMock(),send_animation=AsyncMock(),set_message_reaction=AsyncMock(),get_sticker_set=AsyncMock())
        self.e.stickers={"😄":["test_file_id"]}
        self.e.custom={"😄":[("😄","123")]}

    async def test_sticker_business(self):
        v=await self.e.send(self.b,502,"[[STICKER:😄]]",business="abc")
        self.b.send_sticker.assert_awaited_once()
        self.assertEqual(self.b.send_sticker.await_args.kwargs["business_connection_id"],"abc")
        self.assertIn("Стикер",v)

    async def test_direct_reaction_and_business_fallback(self):
        await self.e.send(self.b,502,"[[REACT:👍]]",message_id=1)
        self.b.set_message_reaction.assert_awaited_once()
        await self.e.send(self.b,502,"[[REACT:👍]]",message_id=1,business="abc")
        self.assertEqual(self.b.set_message_reaction.await_count,1)
        self.assertEqual(self.b.send_message.await_args.kwargs["text"],"👍")
        self.assertEqual(self.b.send_message.await_args.kwargs["business_connection_id"],"abc")

    async def test_custom_emoji_and_definitive_fallback(self):
        await self.e.send(self.b,502,"[[PREMIUM:😄]]")
        entity=self.b.send_message.await_args.kwargs["entities"][0]
        self.assertEqual(entity.length,2)
        self.b.send_message.reset_mock()
        self.b.send_message.side_effect=[BadRequest("custom unavailable"),N()]
        await self.e.send(self.b,502,"[[PREMIUM:😄]]",business="abc")
        self.assertEqual(self.b.send_message.await_count,2)
        self.assertNotIn("entities",self.b.send_message.await_args.kwargs)

    async def test_gif_business(self):
        with patch("expressive.reaction_gif",return_value=b"GIF89a"):
            await self.e.send(self.b,502,"[[GIF:wave]]",business="abc")
        self.b.send_animation.assert_awaited_once()
        self.assertEqual(self.b.send_animation.await_args.kwargs["business_connection_id"],"abc")

    def test_original_animation_decodes(self):
        data=reaction_gif("heart")
        self.assertTrue(data.startswith((b"GIF89a",b"GIF87a")))
        self.assertGreater(len(data),1000)

if __name__=="__main__":
    unittest.main()
