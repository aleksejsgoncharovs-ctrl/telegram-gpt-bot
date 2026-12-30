"""Natural conversational bubbles and bounded, one-shot idle follow-ups."""
import asyncio
import random
import re
import unicodedata
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo

RIGA=ZoneInfo("Europe/Riga")
MIN_NUDGE=15*60
MAX_NUDGE=25*60
MAX_STALENESS=40*60
DAILY_LIMIT=2
FOLLOWUP_TAG="[[FOLLOWUP]]"
NUDGES=("Ау 🙂","Хм)","Ну как там?","Как ты?","👋","🙂","😄","🤔","🙃","👀","😊","😅","🤷")
CLOSED=re.compile(r"(?<!\w)(?:стоп|stop|нет|не пиши|не отвечай|не беспокой|не надо|пока|до завтра|спокойной ночи|занят[аы]?|позже|спасибо|отстань|нет времени|bye|good night|leave me alone|busy|nē|atā|netraucē)(?!\w)",re.I)

def emoji_only(value):
    # Unicode emoji sequences (including flags, ZWJ, modifiers, keycaps), not arbitrary text.
    if not value or len(value)>24:
        return False
    significant=False
    for c in value:
        code=ord(c)
        if c in "\u200d\ufe0e\ufe0f\u20e3" or 0xe0020<=code<=0xe007f:
            continue
        if c in "0123456789#*" and "\u20e3" in value:
            continue
        if unicodedata.category(c) in {"So","Sk"} or 0x2190<=code<=0x27ff:
            significant=True
        else:
            return False
    return significant

def chosen_nudge(value):
    if emoji_only(value): return value
    if value.startswith("GIF_") and value[4:] in {"wave","laugh","heart","think"}: return "[[GIF:"+value[4:]+"]]"
    for prefix in ("STICKER_","PREMIUM_"):
        if value.startswith(prefix) and emoji_only(value[len(prefix):]):
            return "[["+prefix[:-1]+":"+value[len(prefix):]+"]]"
    return False

def parse_reply(answer):
    marker=re.search(r"\[\[FOLLOWUP(?::([^\]]{1,48}))?\]\]",answer)
    wants=False
    if marker:
        chosen=(marker.group(1) or "").strip()
        wants=chosen_nudge(chosen) if chosen else True
    clean=re.sub(r"\[\[FOLLOWUP(?::[^\]]{0,48})?\]\]","",answer).strip()
    chunks=[p.strip() for p in clean.split("|||") if p.strip()]
    if len(chunks)>3:
        chunks=chunks[:2]+[" ".join(chunks[2:])]
    if len(chunks)==1 and len(clean)<420:
        paragraphs=[x.strip() for x in re.split(r"\n\s*\n",clean) if x.strip()]
        if 2<=len(paragraphs)<=3 and all(not x.startswith(("-","•","*","#","1.","2.","3.")) and len(x)<200 for x in paragraphs):
            chunks=paragraphs
    return chunks,wants

async def send_bubbles(send,bubbles):
    for i,part in enumerate(bubbles):
        if i:
            await asyncio.sleep(random.uniform(0.6,1.4))
        await send(part)

class NudgeTracker:
    def __init__(self):
        self.pending={}
        self.daily={}
        self.versions={}
        self.epoch=0
    def cancel(self,key):
        self.pending.pop(key,None)
        self.versions[key]=self.versions.get(key,0)+1
    def clear(self):
        self.pending.clear()
        self.versions.clear()
        self.epoch+=1
    def current(self,key,version):
        return version==(self.epoch,self.versions.get(key,0))
    def arm(self,key,last_user,bubbles,wants,now=None):
        self.cancel(key)
        if not wants or not bubbles or "?" not in " ".join(bubbles):
            return
        if CLOSED.search(last_user) or CLOSED.search(" ".join(bubbles)):
            return
        now=monotonic() if now is None else now
        self.pending[key]=(now+random.uniform(MIN_NUDGE,MAX_NUDGE),now,wants if isinstance(wants,str) else None)
    def due(self,now=None,local=None):
        now=monotonic() if now is None else now
        local=datetime.now(RIGA) if local is None else local
        day=local.date().isoformat()
        # Bound the counter by date, not by potentially unbounded days of RAM state.
        self.daily={k:v for k,v in self.daily.items() if k[0]==day}
        for key,(deadline,armed,chosen) in list(self.pending.items()):
            if now<deadline:
                continue
            self.pending.pop(key,None) # one shot; never retry or rearm this nudge
            if now-armed>MAX_STALENESS or not (local.hour>=9 or local.hour<2):
                continue
            counter=(day,key)
            if self.daily.get(counter,0)>=DAILY_LIMIT:
                continue
            self.daily[counter]=self.daily.get(counter,0)+1
            yield key,chosen or random.choice(NUDGES),(self.epoch,self.versions.get(key,0))
