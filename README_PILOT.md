# Cepelin: Telegram Secretary pilot

Existing bot and token remain unchanged. Upgrade the Railway-connected GitHub repository
with bot.py, pilot.py and requirements.txt; automated deployment from main should follow.
The old commit is the rollback point. Before updating, review the pending OWNER_TELEGRAM_ID
setting in Railway; never expose tokens or API keys. Default OpenAI model: gpt-6.3-astra,
fallback gpt-6.2-sol only for inaccessible model. Responses API (store=false),
60 model calls per UTC day (in memory), passwordless owner commands only by numeric
Telegram user ID. /model astra|sol|terra selects a model at runtime, /model reports actual.

Telegram: BotFather → /mybots → @cepelini_bot → Bot Settings → Secretary Mode.
In the owner's Telegram: Chat Automation → Only selected chats → select only approved adult
test participants → allow replies. Avoid all-chat access. After a new message arrives,
open the private chat with Cepelin and run /chats, then /allow <ID>, then /resume.
The selected chat receives an AI disclosure and opt-in upon its next incoming message.
The participant must reply “ДА, 18+” to use the AI. /pause or /stopall in the owner's
bot chat stops personal automation; “СТОП БОТ” from the participant disables that chat.
Only new private inbound messages are processed; no proactive messages, no secret chats,
no account impersonation, no cross-chat memory. Recent history expires after one hour,
can be cleared with /forget and never survives restart. Restart disables the pilot by default.
Existing group activation and greetings retained; stopping a group stops greetings.

Unit tests: python -m unittest -v test_pilot. Real Telegram/OpenAI API validation must be
performed after deployment with the owner's explicit selected chat. This source package
does not contain any API key or bot token.

For already-informed test participants, set PILOT_CHAT_ID to the exact primary
numeric peer ID and optionally PILOT_EXTRA_CHAT_ID to one additional approved peer.
Set PILOT_ALREADY_INFORMED=true only when both know about the test. Other business
chats are refused. OWNER_TELEGRAM_ID is required as a private environment variable.
The owner still invokes /resume after startup. No automated introduction is sent
to these participants; the test was discussed beforehand. Bot identity remains
honest when asked, and STOP BOT disables the chat in the running process. Remove
that chat from Telegram Chat Automation before restarting or resuming; opt-out
is not persisted across restarts. ALEX_PROFILE may be set as a
private environment variable; do not commit personal profile text into this repo.

## Media test

New photos, Telegram voice messages and round videos are accepted only in the
approved business chats or the owner's direct bot chat and their approved
second test account. Images and Ogg audio are sent inline to OpenAI Responses
(store=false); audio is processed natively by GPT-6.3 Astra. Round videos are
processed as five sampled frames plus extracted audio (not continuous video).
Maximum file 18 MiB, voice 180 s, video note 65 s. No media file is persisted;
video decoding uses a temporary directory that is removed immediately. Only
caption/response text remains in the existing in-memory context. No messages
are downloaded from older chat history; raw media is not logged.
Synthetic image/audio probe runs on startup; video decoder availability is
logged. Run python -m unittest -v test_pilot test_media_input.

## Natural message rhythm

Short turns may use 1–3 separate Telegram messages. A delivered casual conversational turn may receive one neutral follow-up automatically after 25 minutes, even without a question or special marker. The model can suppress this with [[NO_FOLLOWUP]]; explicit closing, refusal, and serious/business terms also suppress it. The timer starts after the last delivered message; the follow-up is sent only if no response arrives (including context-selected standalone Unicode emoji), between 09:00 and 02:00 next day Europe/Riga, max two per day per chat.
Only the two exact configured business chats and the owner/approved second
account's direct bot chats can receive these. Any incoming message, manual
owner reply, connection change, /pause, /stopall, or opt-out cancels pending
follow-ups. No scheduled follow-ups survive a restart; no message is initiated
without a recent actual conversation. Typing indicator is sent only during response generation. No follow-up is sent after a refusal,
farewell, or serious topics.


Expressive replies include Unicode emoji, public Telegram sticker packs chosen by
matching sticker emoji, original in-process animated GIF pictograms, and custom
emoji from an available public pack. Direct bot chats can receive native free
message reactions. Business sendMessage does not expose a business connection
parameter for setMessageReaction, so there reactions are sent as ordinary emoji
messages, not applied to unrelated direct messages. Unsupported custom emoji or
stickers fall back to Unicode emoji. Incoming static and video stickers, and GIFs are read as media; TGS stickers use their Unicode emoji label. No paid reactions, personal favorites access,
external GIF search provider or account credential is used.
