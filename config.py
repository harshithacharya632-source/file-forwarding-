import os

class Config:
    API_ID = os.environ.get("API_ID", "")
    API_HASH = os.environ.get("API_HASH", "")
    BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
    BOT_SESSION = os.environ.get("BOT_SESSION", "forward-bot")  
    DB_URL = os.environ.get("DB_URL", "")
    PORT = os.environ.get("PORT", "8080")
    START_PIC = os.environ.get("START_PIC", "")  # optional: image URL(s), space separated
    DB_NAME = os.environ.get("DB_NAME", "cluster0")
    OWNER_ID = [int(id) for id in os.environ.get("OWNER_ID", '').split()]
    # the bot restarts itself if it freezes ("False" = off)
    WATCHDOG = os.environ.get("WATCHDOG", "True").strip().lower() not in ("false", "0", "no", "off")
    # new users must be approved by the owner before they can use the bot ("False" = everybody can use it)
    NEED_APPROVAL = os.environ.get("NEED_APPROVAL", "True").strip().lower() not in ("false", "0", "no", "off")


class temp(object): 
    lock = {}               # forward id -> True while that forward is running  (/unequify uses the user id)
    CANCEL = {}             # forward id -> True when the user pressed Cancel
    forwardings = 0
    BANNED_USERS = []
    IS_FRWD_CHAT = []
    PAUSE = {}              # forward id -> True while that forward is paused
    BEAT = {}               # forward id -> time of the last sign of life of that forward (stall guard)
    CLIENTS = {}            # user_id -> the bot / userbot client shared by the running forwards of the user
    SHUTTING_DOWN = False   # True while the bot is restarting -> running forwards keep their saved progress
