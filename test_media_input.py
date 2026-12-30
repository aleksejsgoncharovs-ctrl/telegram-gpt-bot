import os
os.environ.setdefault("OPENAI_API_KEY","test-key-not-real")
import base64
import tempfile
import subprocess
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace as N
from datetime import datetime, timezone
from telegram import Update, Message, Chat, User, BusinessConnection, BusinessBotRights, PhotoSize, Voice, VideoNote
from media_input import fetch_media, synthetic_inputs, decode_video, ffmpeg_executable, MAX_FILE
from pilot import Pilot, AI, PERSONA

OWNER=501
ALLOWED=502
OTHER=503
C=BusinessConnection("abc",User(OWNER,"Owner",False),OWNER,datetime.now(timezone.utc),True,BusinessBotRights(can_reply=True))

def event(i,peer=ALLOWED,**kwargs):
    return Update(i,business_message=Message(i,datetime.now(timezone.utc),Chat(peer,"private"),from_user=User(peer,"Tester",False),business_connection_id="abc",**kwargs))

class TestMedia(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.ai=N(answer=AsyncMock(return_value="Test answer"),actual_model="mock",count=0)
        self.bot=N(get_business_connection=AsyncMock(return_value=C),send_message=AsyncMock(),get_file=AsyncMock())
        self.ctx=N(bot=self.bot)
        self.p=Pilot(OWNER,self.ai)
        self.p.fixed_chat_id=ALLOWED
        self.p.informed=True
        self.p.enabled=True
        self.img,self.audio=synthetic_inputs()

    async def test_photo_from_allowed_chat(self):
        photo=PhotoSize("x","y",64,64,file_size=100)
        with patch("pilot.fetch_media",AsyncMock(return_value=[self.img])) as fetch:
            await self.p.handle_update(event(1,photo=[photo],caption="Caption"),self.ctx)
            fetch.assert_awaited_once()
            self.assertEqual(self.ai.answer.await_args.kwargs["media"],[self.img])
            self.bot.send_message.assert_awaited_once()
            self.assertNotIn("base64",str(self.p.history))
        # Media from an unapproved chat must not be downloaded.
        with patch("pilot.fetch_media",AsyncMock()) as fetch:
            await self.p.handle_update(event(2,OTHER,photo=[photo]),self.ctx)
            fetch.assert_not_awaited()

    async def test_voice_and_video_in_allowed_chat(self):
        voice=Voice("v","vu",1,file_size=100)
        video=VideoNote("n","nu",240,1,file_size=1000)
        with patch("pilot.fetch_media",AsyncMock(return_value=[self.audio])) as fetch:
            await self.p.handle_update(event(3,voice=voice),self.ctx)
            self.assertEqual(fetch.await_args.args[2],"voice")
            await self.p.handle_update(event(4,video_note=video),self.ctx)
            self.assertEqual(fetch.await_args.args[2],"video_note")
            self.assertEqual(self.ai.answer.await_count,2)

    async def test_paused_and_optout_no_download(self):
        v=Voice("v","vu",1,file_size=100)
        self.p.enabled=False
        with patch("pilot.fetch_media",AsyncMock()) as fetch:
            await self.p.handle_update(event(5,voice=v),self.ctx)
            fetch.assert_not_awaited()
        self.p.enabled=True
        self.ai.answer.return_value="[[STOP_BOT]]"
        with patch("pilot.fetch_media",AsyncMock(return_value=[self.audio])) as fetch:
            await self.p.handle_update(event(6,voice=v),self.ctx)
            self.assertIn(ALLOWED,self.p.blocked)
            self.bot.send_message.assert_not_awaited()
            await self.p.handle_update(event(7,voice=v),self.ctx)
            fetch.assert_awaited_once()

    async def test_inline_payload_forces_astra_on_audio(self):
        mock=N(responses=N(create=AsyncMock(return_value=N(model="gpt-6.3-astra",output_text="ok"))))
        ai=AI(mock);ai.requested_model="gpt-6.2-sol"
        self.assertEqual(await ai.answer(PERSONA,[{"role":"user","content":"Test"}],media=[self.img,self.audio]),"ok")
        args=mock.responses.create.await_args.kwargs
        self.assertEqual(args["model"],"gpt-6.3-astra")
        self.assertFalse(args["store"])
        self.assertEqual([x["type"] for x in args["input"][-1]["content"]],["input_text","input_image","input_audio"])

    async def test_download_photo_and_voice_formats(self):
        image_bytes=base64.b64decode(self.img["image_url"].split(",")[1])
        f=N(file_size=len(image_bytes),download_as_bytearray=AsyncMock(return_value=bytearray(image_bytes)))
        self.bot.get_file.return_value=f
        m=N(photo=[N(file_id="x",file_size=len(image_bytes))])
        self.assertEqual((await fetch_media(m,self.bot,"photo"))[0],self.img)
        v=N(voice=N(file_id="v",file_size=10,duration=1))
        f.download_as_bytearray.return_value=bytearray(b"OggS"+"x".encode())
        self.assertTrue((await fetch_media(v,self.bot,"voice"))[0]["audio_url"].startswith("data:audio/ogg;base64,"))
        m.photo[0].file_size=MAX_FILE+1
        self.bot.get_file.reset_mock()
        with self.assertRaises(Exception): await fetch_media(m,self.bot,"photo")
        self.bot.get_file.assert_not_awaited()

    def test_video_frames_and_audio_synthetic(self):
        ffmpeg=ffmpeg_executable()
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"synthetic.mp4"
            subprocess.run([ffmpeg,"-nostdin","-hide_banner","-loglevel","error","-f","lavfi","-i","color=c=red:s=128x128:d=2","-f","lavfi","-i","sine=frequency=660:duration=2","-shortest","-pix_fmt","yuv420p","-c:v","libx264","-c:a","aac",str(f)],check=True,timeout=20,capture_output=True)
            parts=decode_video(f.read_bytes(),2)
        self.assertEqual(sum(p["type"]=="input_image" for p in parts),5)
        self.assertEqual(sum(p["type"]=="input_audio" for p in parts),1)

if __name__=="__main__":
    unittest.main()
