"""
bot.py - Two-way Telegram bot: answers commands and buttons from your chat

Runs in a background thread next to the dashboard (started once by app.py).
- /status is answered right away from SNAPSHOT (the dashboard refreshes it).
- Actions (scenarios, +10 min, live on/off, report) go into COMMANDS; the
  dashboard picks them up within a second or two and applies them.
Only the chat_id in secrets.toml is obeyed; anyone else is ignored.
"""
import queue
import threading
import time

import requests

COMMANDS = queue.Queue()
SNAPSHOT = {"text": "The dashboard has not sent any data yet.", "at": 0.0}

POLL_TIMEOUT = 25

HELP = (
    "☀️ Smart Solar bot\n\n"
    "/status: live state of the system\n"
    "/report: report of the current day (PDF + CSV)\n"
    "/sunny /cloudy /highload /lowbattery: scenarios\n"
    "/step: advance 10 minutes\n"
    "/live: start or pause the live simulation\n"
    "/auto: auto day profile on or off\n"
    "/heat: heat-now (a) for the battery thermostat\n"
    "/wash: run the washing machine\n"
    "/menu: show the buttons"
)

KEYBOARD = {"inline_keyboard": [
    [{"text": "📟 Status", "callback_data": "status"},
     {"text": "📊 Report", "callback_data": "report"}],
    [{"text": "☀️ Sunny", "callback_data": "preset:Sunny Day"},
     {"text": "☁️ Cloudy", "callback_data": "preset:Cloudy Day"}],
    [{"text": "⚡ High load", "callback_data": "preset:High Load"},
     {"text": "🪫 Low battery", "callback_data": "preset:Low Battery"}],
    [{"text": "⏩ +10 min", "callback_data": "advance:10"},
     {"text": "⏯ Live on/off", "callback_data": "live"}],
    [{"text": "🌗 Auto day on/off", "callback_data": "auto"}],
    [{"text": "🔥 Heat now", "callback_data": "heat"},
     {"text": "🧺 Washing machine", "callback_data": "wash"}],
]}

TEXT_COMMANDS = {
    "/sunny": "preset:Sunny Day", "/cloudy": "preset:Cloudy Day",
    "/highload": "preset:High Load", "/lowbattery": "preset:Low Battery",
    "/step": "advance:10", "/live": "live", "/auto": "auto",
    "/status": "status", "/report": "report", "/heat": "heat", "/wash": "wash",
}

ACK = {
    "advance": "⏩ Advancing 10 minutes…",
    "live": "⏯ Toggling the live simulation…",
    "auto": "🌗 Toggling the auto day profile…",
    "report": "📊 Preparing the report…",
    "heat": "🔥 Sending heat-now (a) to the thermostat…",
    "wash": "🧺 Sending the washing-machine request…",
}


class Bot(threading.Thread):
    def __init__(self, token, chat_id):
        super().__init__(daemon=True, name="telegram-bot")
        self.api = f"https://api.telegram.org/bot{token}"
        self.chat_id = str(chat_id)
        self.offset = None
        self.stop_event = threading.Event()
        self.last_error = ""

    # -------- Telegram helpers --------
    def call(self, method, timeout=(3, 10), **data):
        try:
            r = requests.post(f"{self.api}/{method}", json=data, timeout=timeout)
            return r.json()
        except (requests.RequestException, ValueError) as e:
            self.last_error = str(e)[:120]
            return {}

    def reply(self, text, keyboard=False):
        data = {"chat_id": self.chat_id, "text": text}
        if keyboard:
            data["reply_markup"] = KEYBOARD
        self.call("sendMessage", **data)

    # -------- Main loop --------
    def run(self):
        self.call("setMyCommands", commands=[
            {"command": c.strip("/"), "description": d} for c, d in [
                ("/status", "Live state"), ("/report", "Day report"),
                ("/step", "Advance 10 min"), ("/live", "Live on/off"),
                ("/auto", "Auto day on/off"), ("/heat", "Heat the battery now"),
                ("/wash", "Run the washing machine"), ("/menu", "Buttons")]])
        while not self.stop_event.is_set():
            params = {"timeout": POLL_TIMEOUT, "allowed_updates": ["message", "callback_query"]}
            if self.offset is not None:
                params["offset"] = self.offset
            res = self.call("getUpdates", timeout=(3, POLL_TIMEOUT + 10), **params)
            if not res.get("ok"):
                time.sleep(5)          # no internet / another getUpdates running
                continue
            for upd in res["result"]:
                self.offset = upd["update_id"] + 1
                try:
                    self.handle(upd)
                except Exception as e:  # never let one bad update kill the bot
                    self.last_error = str(e)[:120]

    def handle(self, upd):
        if "callback_query" in upd:
            cq = upd["callback_query"]
            self.call("answerCallbackQuery", callback_query_id=cq["id"])
            if str(cq["message"]["chat"]["id"]) != self.chat_id:
                return
            self.action(cq.get("data", ""))
            return

        msg = upd.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != self.chat_id:
            return
        cmd = (msg.get("text") or "").split()[0].split("@")[0].lower() if msg.get("text") else ""
        if cmd in ("/start", "/help", "/menu"):
            self.reply(HELP, keyboard=True)
        elif cmd in TEXT_COMMANDS:
            self.action(TEXT_COMMANDS[cmd])
        else:
            self.reply("I don't know that command.\n\n" + HELP, keyboard=True)

    def action(self, data):
        kind, _, arg = data.partition(":")
        if kind == "status":
            age = time.time() - SNAPSHOT["at"]
            text = SNAPSHOT["text"]
            if SNAPSHOT["at"] and age > 15:
                text += f"\n\n⚠️ Dashboard last updated {age:.0f} s ago (is the browser tab open?)"
            self.reply(text, keyboard=True)
            return
        COMMANDS.put((kind, arg))
        if kind == "preset":
            self.reply(f"🎛 Applying scenario: {arg}")
        else:
            self.reply(ACK.get(kind, "OK"))


_bot = None


def ensure_running(token, chat_id):
    """Start the bot once per process; restart it if the token or chat changed."""
    global _bot
    if (_bot and _bot.is_alive() and _bot.api.endswith(f"bot{token}")
            and _bot.chat_id == str(chat_id)):
        return _bot
    stop()
    _bot = Bot(token, chat_id)
    _bot.start()
    return _bot


def stop():
    global _bot
    if _bot:
        _bot.stop_event.set()
        _bot = None


def is_running():
    return bool(_bot and _bot.is_alive())


def update_snapshot(text):
    SNAPSHOT["text"] = text
    SNAPSHOT["at"] = time.time()


def pending_commands():
    """All commands waiting for the dashboard (removes them from the queue)."""
    out = []
    while True:
        try:
            out.append(COMMANDS.get_nowait())
        except queue.Empty:
            return out


def has_pending():
    return not COMMANDS.empty()
