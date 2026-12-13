"""
test_telegram.py - check the Telegram setup step by step
Run from the project folder:  python test_telegram.py
"""
import sys
from pathlib import Path

import requests

try:
    import tomllib                      # Python 3.11+
except ModuleNotFoundError:
    import tomli as tomllib             # pip install tomli

path = Path(".streamlit") / "secrets.toml"
if not path.exists():
    sys.exit(f"❌ {path} not found. Create the .streamlit folder next to app.py "
             "and put secrets.toml inside it.")

tg = tomllib.loads(path.read_text(encoding="utf-8"))["telegram"]
token, chat_id = str(tg["token"]).strip(), str(tg["chat_id"]).strip()
if not token or "PASTE" in token.upper():
    sys.exit(f"❌ No bot token yet. Open {path} and replace PASTE_YOUR_BOT_TOKEN_HERE "
             "with the token from @BotFather.")
api = f"https://api.telegram.org/bot{token}"
print(f"✅ Found {path}")

# 1) Is the token valid?
try:
    me = requests.get(f"{api}/getMe", timeout=10).json()
except requests.RequestException as e:
    sys.exit(f"❌ Can't reach api.telegram.org: {e}\n   Check internet / try a VPN.")
if not me.get("ok"):
    sys.exit(f"❌ Token rejected: {me.get('description')}\n   Get a new token from @BotFather.")
print(f"✅ Token OK — bot is @{me['result']['username']}")

# 2) Which chats have talked to the bot?
upd = requests.get(f"{api}/getUpdates", timeout=10).json()
chats = {str(u[k]["chat"]["id"]) for u in upd.get("result", [])
         for k in ("message", "channel_post") if k in u}
if chats:
    print(f"ℹ️  Chat IDs that messaged the bot: {', '.join(chats)}")
    if chat_id not in chats:
        print(f"⚠️  Your chat_id {chat_id} is NOT in that list — probably wrong.")

# 3) Send a real message
r = requests.post(f"{api}/sendMessage",
                  data={"chat_id": chat_id, "text": "🧪 test_telegram.py works!"},
                  timeout=10).json()
if r.get("ok"):
    print("✅ Message sent — check Telegram.")
else:
    print(f"❌ Send failed: {r.get('description')}")
    print(f"   Open t.me/{me['result']['username']}, press START, then run this again.")
