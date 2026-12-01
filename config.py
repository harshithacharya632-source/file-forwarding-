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
    # new users must be approved by the owner before they can use the bot ("False" = everybody can use it)
    NEED_APPROVAL = os.environ.get("NEED_APPROVAL", "True").strip().lower() not in ("false", "0", "no", "off")


class temp(object): 
    lock = {}
    CANCEL = {}
    forwardings = 0
    BANNED_USERS = []
    IS_FRWD_CHAT = []
    PAUSE = {}              # user_id -> True while the forward is paused
    ACTIVE = {}             # user_id -> id of the forward that is running (for /status)
    SHUTTING_DOWN = False   # True while the bot is restarting -> running forwards keep their saved progress
    

