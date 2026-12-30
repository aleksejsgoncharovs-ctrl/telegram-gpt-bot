"""Natural conversational bubbles and bounded, one-shot idle follow-ups."""
import asyncio
import random
import logging
import re
import unicodedata
from datetime import datetime
from time import monotonic
from zoneinfo import ZoneInfo

RIGA=ZoneInfo("Europe/Riga")
NUDGE_DELAY=25*60
log=logging.getLogger("cepelin")
MAX_STALENESS=40*60
DAILY_LIMIT=2
FOLLOWUP_TAG="[[FOLLOWUP]]"
NUDGES=("Ау 🙂","Хм)","Ну как там?","Как ты?","👋","🙂","😄","🤔","🙃","👀","😊","😅","🤷")
CLOSED=re.compile(r"(?<!\w)(?:стоп|stop|не пиши|не отвечай|не беспокой|не надо|до завтра|спокойной ночи|занят[аы]?|позже|отстань|нет времени|не хочу|bye|good night|leave me alone|busy|netraucē)(?!\w)|^\s*(?:нет|спасибо|пока|nē|atā|thanks)[.!…\s]*$",re.I)
# Do not follow up automatically on clearly sensitive or business-related exchanges.
SERIOUS=re.compile(r"(?<!\w)(?:сч[её]т[ауы]?|оплат\w*|договор\w*|задолж\w*|судеб\w*|авари\w*|болезн\w*|диагноз\w*|травм\w*|смерть|похорон\w*|invoice\w*|payment\w*|contract\w*|emergency|diagnosis|funeral|rēķin\w*|maksājum\w*)(?!\w)",re.I)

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
    wants=True  # automatic by default after a delivered conversational turn
    if marker:
        chosen=(marker.group(1) or "").strip()
        wants=chosen_nudge(chosen) if chosen else True
    if "[[NO_FOLLOWUP]]" in answer or "[[STOP_BOT]]" in answer:
        wants=False
    clean=re.sub(r"\[\[(?:FOLLOWUP(?::[^\]]{0,48})?|NO_FOLLOWUP)\]\]","",answer).strip()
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
        if self.pending.pop(key,None) is not None:
            log.info("Idle follow-up canceled (%s)", "direct" if key[0]=="direct" else "business")
        self.versions[key]=self.versions.get(key,0)+1
    def clear(self):
        self.pending.clear()
        self.versions.clear()
        self.epoch+=1
    def current(self,key,version):
        return version==(self.epoch,self.versions.get(key,0))
    def arm(self,key,last_user,bubbles,wants,now=None):
        self.cancel(key)
        route="direct" if key[0]=="direct" else "business"
        reply=" ".join(bubbles)
        if not wants or not bubbles or all(part.startswith("[[REACT:") for part in bubbles):
            log.info("Idle follow-up not armed (%s): suppressed or no message",route)
            return
        if CLOSED.search(last_user) or CLOSED.search(reply) or SERIOUS.search(last_user) or SERIOUS.search(reply):
            log.info("Idle follow-up not armed (%s): closed or serious",route)
            return
        now=monotonic() if now is None else now
        self.pending[key]=(now+NUDGE_DELAY,now,wants if isinstance(wants,str) else None)
        log.info("Idle follow-up armed (%s): 25 minutes",route)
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
                log.info("Idle follow-up skipped: stale or quiet hours")
                continue
            counter=(day,key)
            if self.daily.get(counter,0)>=DAILY_LIMIT:
                log.info("Idle follow-up skipped: daily cap")
                continue
            self.daily[counter]=self.daily.get(counter,0)+1
            yield key,chosen or random.choice(NUDGES),(self.epoch,self.versions.get(key,0))
