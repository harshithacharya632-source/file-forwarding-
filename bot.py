import asyncio
import logging 
import logging.config
from database import db 
from config import Config, temp
from aiohttp import web
from plugins import web_server
from plugins.autofwd import auto_forward_loop
from plugins.regix import resume_forwards
from plugins.safety import start_watchdog, install_error_logging, log_task_errors
from pyrogram import Client, __version__, idle
from pyrogram.raw.all import layer 
from pyrogram.enums import ParseMode
from pyrogram.errors import FloodWait 

logging.config.fileConfig('logging.conf')
logging.getLogger().setLevel(logging.INFO)
logging.getLogger("pyrogram").setLevel(logging.ERROR)

PORT = Config.PORT

class Bot(Client): 
    def __init__(self):
        super().__init__(
            Config.BOT_SESSION,
            api_hash=Config.API_HASH,
            api_id=Config.API_ID,
            plugins={
                "root": "plugins"
            },
            workers=200,   # a worker is only a waiting task; more of them = less chance that busy prompts block the bot
            bot_token=Config.BOT_TOKEN
        )
        self.log = logging

    async def start(self):
        await super().start()
        me = await self.get_me()
        logging.info(f"{me.first_name} with for pyrogram v{__version__} (Layer {layer}) started on @{me.username}.")
        self.id = me.id
        self.username = me.username
        self.first_name = me.first_name
        self.set_parse_mode(ParseMode.DEFAULT)
        text = "**ʙᴏᴛ ʀᴇꜱᴛᴀʀᴛᴇᴅ!**\n♻️ Yᴏᴜʀ ꜰᴏʀᴡᴀʀᴅ ᴡɪʟʟ ᴄᴏɴᴛɪɴᴜᴇ ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ."
        logging.info(text)
        success = failed = 0
        users = await db.get_all_frwd()
        app = web.AppRunner(await web_server())
        await app.setup()
        bind_address = "0.0.0.0"
        await web.TCPSite(app, bind_address, PORT).start()
        install_error_logging()                      # every unexpected error is written to the log
        log_task_errors(asyncio.create_task(auto_forward_loop(self)), 'auto forward')
        log_task_errors(asyncio.create_task(resume_forwards(self)), 'resume forwards')   # continue forwards that were running before the restart
        start_watchdog(self)                         # restarts the bot by itself if it freezes
        
        await idle()
        temp.SHUTTING_DOWN = True
        logging.info("OK")
        notified = set()
        async for user in users:
           chat_id = user['user_id']
           if chat_id in notified:      # a user can have up to 3 forwards: one notice is enough
              continue
           notified.add(chat_id)
           try:
              await self.send_message(chat_id, text)
              success += 1
           except FloodWait as e:
              await asyncio.sleep(e.value + 1)
              await self.send_message(chat_id, text)
              success += 1
           except Exception as e:
              logging.warning(f"Could not send the restart notice to {chat_id}: {e!r}")
              failed += 1 
    #    await self.send_message("venombotsupport", text)
        if (success + failed) != 0:
           await db.rmve_frwd(all=True)
           logging.info(f"Restart message status"
                 f"success: {success}"
                 f"failed: {failed}")

    async def stop(self, *args):
        msg = f"@{self.username} stopped. Bye."
        await super().stop()
        logging.info(msg)
