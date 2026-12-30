"""Telegram-native expressive replies. No private libraries, paid reactions, or external GIF feeds."""
import asyncio
import logging
import math
import random
import re
import subprocess
from functools import lru_cache
from telegram import MessageEntity, ReactionTypeEmoji, InputFile
from telegram.error import BadRequest
from media_input import ffmpeg_executable
from rhythm import emoji_only

log=logging.getLogger("cepelin")
STICKER_SETS=("StripedCat","HamsterBernard","CatCatCat","Catz5Anim")
CUSTOM_SETS=("PixelPigeonEmoji",)
GIFS={"wave":"👋","laugh":"😄","heart":"❤️","think":"🤔"}
REACTIONS={"👍","👎","❤️","🔥","🥰","👏","😁","🤔","🤯","😱","🤬","😢","🎉","🤩","🤮","💩","🙏","👌","🕊","🤡","🥱","🥴","😍","🐳","❤️‍🔥","🌚","🌭","💯","🤣","⚡","🍌","🏆","💔","🤨","😐","🍓","🍾","💋","🖕","😈","😴","😭","🤓","👻","👨‍💻","👀","🎃","🙈","😇","😨","🤝","✍","🤗","🫡","🎅","🎄","☃","💅","🤪","🗿","🆒","💘","🙉","🦄","😘","💊","🙊","😎","👾","🤷","🤷‍♂️","🤷‍♀️","😡"}
MARKER=re.compile(r"^\[\[(STICKER|PREMIUM|REACT|GIF):(.{1,32})\]\]$")

def norm(value):
    return value.replace("\ufe0f","").replace("\ufe0e","").strip()

@lru_cache(maxsize=4)
def reaction_gif(kind):
    # Original small animated pictogram, no external photos, clips, or copyrighted material.
    if kind not in GIFS: raise ValueError("unknown animation")
    n=144;frames=[]
    for i in range(16):
        t=2*math.pi*i/16
        pulse=1+0.09*math.sin(t)
        frame=bytearray((244,247,253)*(n*n))
        for y in range(n):
            for x in range(n):
                dx=(x-72)/pulse;dy=(y-70)/pulse
                color=None
                if kind=="heart":
                    X=dx/42;Y=-dy/42
                    if (X*X+Y*Y-1)**3-X*X*Y**3 <= 0: color=(235,70,104)
                elif kind=="wave":
                    # Bouncing yellow hand shape with four rounded fingers and a palm.
                    dy=dy-6*math.sin(t)
                    if (dx/29)**2+((dy-10)/26)**2<=1: color=(245,183,63)
                    for j in range(4):
                        fx=-24+j*15;fy=-24-(8 if j in (1,2) else 0)
                        if ((dx-fx)/7.5)**2+((dy-fy)/24)**2<=1: color=(245,183,63)
                    if ((dx+32)/12)**2+((dy-6)/16)**2<=1: color=(245,183,63)
                    # two motion lines
                    if (dx<-44 and -24<dy<-10 and int(dy)%5>1) or (dx>42 and -29<dy<-15 and int(dy)%5>1): color=(97,131,183)
                else:
                    if dx*dx+dy*dy<46*46: color=(255,207,70)
                    if ((dx-17)**2+(dy+13)**2<35 or (dx+17)**2+(dy+13)**2<35): color=(36,40,54)
                    if kind=="laugh" and (dx/23)**2+((dy-13)/11)**2<1 and dy>5:
                        color=(52,40,42) if dy<17 else (239,100,129)
                    if kind=="think" and ((dx-9)/13)**2+((dy-15)/3)**2<1: color=(36,40,54)
                    if kind=="think" and (dx-31)**2+(dy-26)**2<11*11: color=(237,160,45)
                if color:
                    pos=(y*n+x)*3;frame[pos:pos+3]=bytes(color)
        frames.append(frame)
    proc=subprocess.run([ffmpeg_executable(),"-nostdin","-hide_banner","-loglevel","error","-f","rawvideo","-pixel_format","rgb24","-video_size",f"{n}x{n}","-framerate","10","-i","pipe:0","-loop","0","-f","gif","pipe:1"],input=b"".join(frames),capture_output=True,timeout=15,check=True)
    return proc.stdout

class Expressive:
    def __init__(self):
        self.stickers={}
        self.custom={}
    async def load(self,bot):
        for name in (*STICKER_SETS,*CUSTOM_SETS):
            try:
                pack=await bot.get_sticker_set(name)
                for sticker in pack.stickers:
                    key=norm(sticker.emoji or "")
                    if not key: continue
                    if sticker.custom_emoji_id:
                        self.custom.setdefault(key,[]).append((sticker.emoji,sticker.custom_emoji_id))
                    elif name in STICKER_SETS:
                        self.stickers.setdefault(key,[]).append(sticker.file_id)
            except Exception as exc:
                log.info("Expressive pack unavailable: %s",type(exc).__name__)
        log.info("Expressive catalog ready: sticker moods=%d custom emoji moods=%d",len(self.stickers),len(self.custom))
    async def send(self,bot,chat_id,part,*,business=None,message_id=None):
        args={"chat_id":chat_id}
        if business:
            args.update(business_connection_id=business,protect_content=True)
        matched=MARKER.fullmatch(part.strip())
        if not matched:
            await bot.send_message(**args,text=part)
            return part
        category,value=matched.groups()
        value=value.strip()
        fallback=GIFS.get(value,"🙂") if category=="GIF" else (value if emoji_only(value) else "🙂")
        try:
            if category=="STICKER" and emoji_only(value):
                ids=self.stickers.get(norm(value),[])
                if ids:
                    await bot.send_sticker(**args,sticker=random.choice(ids))
                    log.info("Expressive sticker sent")
                    return "[Стикер "+fallback+"]"
            elif category=="GIF" and value in GIFS:
                data=await asyncio.to_thread(reaction_gif,value)
                await bot.send_animation(**args,animation=InputFile(data,filename="reaction.gif"))
                log.info("Expressive GIF sent")
                return "[GIF "+fallback+"]"
            elif category=="PREMIUM" and emoji_only(value):
                custom=self.custom.get(norm(value),[])
                if custom:
                    alt,cid=random.choice(custom)
                    entity=MessageEntity(type="custom_emoji",offset=0,length=len(alt.encode("utf-16-le"))//2,custom_emoji_id=cid)
                    await bot.send_message(**args,text=alt,entities=[entity])
                    log.info("Expressive custom emoji sent")
                    return alt
            elif category=="REACT" and not business and message_id and value in REACTIONS:
                await bot.set_message_reaction(chat_id=chat_id,message_id=message_id,reaction=[ReactionTypeEmoji(value)])
                log.info("Expressive message reaction sent")
                return "[Реакция "+value+"]"
        except BadRequest as exc:
            # Definitive unsupported API request, safe fallback to ordinary emoji.
            log.info("Expressive %s unavailable: %s",category,type(exc).__name__)
        await bot.send_message(**args,text=fallback)
        return fallback
