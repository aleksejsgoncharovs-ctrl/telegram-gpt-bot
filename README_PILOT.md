# Cepelin: Telegram Secretary pilot

Existing bot and token remain unchanged. Upgrade the Railway-connected GitHub repository
with bot.py, pilot.py and requirements.txt; automated deployment from main should follow.
The old commit is the rollback point. Before updating, review the pending OWNER_TELEGRAM_ID
setting in Railway; never expose tokens or API keys. Default OpenAI model: gpt-6.3-astra,
fallback gpt-6.2-sol only for inaccessible model. Responses API (store=false),
60 model calls per UTC day (in memory), passwordless owner commands only by numeric
Telegram user ID. /model astra|sol|terra selects a model at runtime, /model reports actual.

Telegram: BotFather → /mybots → @cepelini_bot → Bot Settings → Secretary Mode.
In the owner's Telegram: Chat Automation → Only selected chats → select one adult
test participant → allow replies. Avoid all-chat access. After a new message arrives,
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

For a single already-informed test participant, set PILOT_CHAT_ID to that exact
numeric peer ID and PILOT_ALREADY_INFORMED=true. Other business chats are refused.
The owner still invokes /resume after startup. No automated introduction is sent
to this participant; the test was discussed beforehand. Bot identity remains
honest when asked, and STOP BOT disables the chat. ALEX_PROFILE may be set as a
private environment variable; do not commit personal profile text into this repo.
