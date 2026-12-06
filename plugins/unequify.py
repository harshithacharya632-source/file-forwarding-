import logging


from pyrogram.errors import UserNotParticipant
from pyrogram.errors import FloodWait
import re, asyncio
from database import db
from config import temp
from .public import SYD_CHANNELS
from .regix import user_tids
from .test import CLIENT , start_clone_bot
from translation import Translation
from pyrogram import Client, filters, enums
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CLIENT = CLIENT()
COMPLETED_BTN = InlineKeyboardMarkup(
   [
      [InlineKeyboardButton('◈ Uᴩᴅᴀᴛᴇ ◈', url='https://t.me/trendi_Backup')],
      [InlineKeyboardButton('⦿ Sᴜᴩᴩᴏʀᴛ ⦿', url='https://t.me/Goflix_Disscussion')]
   ]
)

CANCEL_BTN = InlineKeyboardMarkup([[InlineKeyboardButton('⛒ Cᴀɴᴄᴇʟ ⛒', 'terminate_frwd')]])





logger = logging.getLogger(__name__)

@Client.on_message(filters.command("unequify") & filters.private)
async def unequify(client, message):
   user_id = message.from_user.id
   temp.CANCEL[user_id] = False
   if (temp.lock.get(user_id) and str(temp.lock.get(user_id))=="True") or user_tids(user_id):
      return await message.reply("Pʟᴇᴀꜱᴇ Wᴀɪᴛ Uɴᴛɪʟ Pʀᴇᴠɪᴏᴜꜱ Tᴀꜱᴋ Iꜱ Cᴏᴍᴩʟᴇᴛᴇᴅ")
   _bot = await db.get_bot(user_id)
   not_joined_channels = []
   if not _bot:
      return await message.reply("Nᴇᴇᴅ A Bᴏᴛ Foʀ Tʜɪꜱ Pʀᴏᴄᴇꜱꜱ. Pʟᴇᴀꜱᴇ Aᴅᴅ A Bᴏᴛ Uꜱɪɴɢ /settings")
   for channel in SYD_CHANNELS:
        try:
            user = await client.get_chat_member(channel, message.from_user.id)
            if user.status in {"kicked", "left"}:
                not_joined_channels.append(channel)
        except UserNotParticipant:
            not_joined_channels.append(channel)
            
   if not_joined_channels:
       buttons = [
           [
               InlineKeyboardButton(
                   text=f"✧ Jᴏɪɴ {channel.capitalize().replace('_', ' ')}✧", url=f"https://t.me/{channel}"
               )
           ]
       for channel in not_joined_channels
       ]
       buttons.append(
           [
               InlineKeyboardButton(
                   text="☑ ᴊᴏɪɴᴇᴅ ☑", callback_data="check_subscription"
               )
           ]
       )

       text = "**Sᴏʀʀʏ, ʏᴏᴜ ʜᴀᴠᴇ ᴛᴏ ᴊᴏɪɴ ɪɴ ᴏᴜʀ ᴍᴀɪɴ ᴄʜᴀɴɴᴇʟꜱ ᴛᴏ ᴜꜱᴇ ᴛʜɪꜱ ꜰᴇᴀᴛᴜʀᴇ, ᴩʟᴇᴀꜱᴇ ᴅᴏ ꜱᴏ ᴛᴏ ᴄᴏɴᴛɪɴᴜᴇ.. ⚡ .**"
       return await message.reply_text(text=text, reply_markup=InlineKeyboardMarkup(buttons))
        
   target = await client.ask(user_id, text="Forward The Last Message From Target Chat Or Send Last Message Link.\n/cancel - To Cancel This Process")
   if target.text and target.text.startswith("/"):
      return await message.reply("Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !")
   elif target.forward_from_chat and target.forward_from_chat.type in [enums.ChatType.CHANNEL, enums.ChatType.SUPERGROUP]:
      last_msg_id = target.forward_from_message_id
      chat_id = target.forward_from_chat.username or target.forward_from_chat.id
   elif target.text:
      regex = re.compile(r"(https://)?(t\.me/|telegram\.me/|telegram\.dog/)(c/)?(\d+|[a-zA-Z_0-9]+)/(\d+)$")
      match = regex.match(target.text.replace("?single", ""))
      if not match:
         return await message.reply('Iɴᴠᴀʟɪᴅ Lɪɴᴋ !')
      chat_id = match.group(4)
      last_msg_id = int(match.group(5))
      if chat_id.isnumeric():
         chat_id  = int(("-100" + chat_id))
   else:
        return await message.reply_text("Iɴᴠᴀʟɪᴅ !")
   confirm = await client.ask(user_id, text="Sᴇɴᴅ /yes To Sᴛᴀʀᴛ Tʜᴇ Pʀᴏᴄᴇꜱꜱ Aɴᴅ /no To Cᴀɴᴄᴇʟ Tʜɪꜱ Pʀᴏᴄᴇꜱꜱ!")
   if confirm.text.lower() == '/no':
      return await confirm.reply("Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !")
   sts = await confirm.reply("Pʀᴏᴄᴇꜱꜱɪɴɢ...")
   try:
      bot = await start_clone_bot(CLIENT.client(_bot))
   except Exception as e:
      logger.error(f"[unequify {user_id}] could not start the bot/userbot: {e!r}")
      return await sts.edit(e)
   try:
       k = await bot.send_message(chat_id, text="Tᴇꜱᴛɪɴɢ")
       await k.delete()
   except Exception as e:
       logger.error(f"[unequify {user_id}] cannot post in {chat_id}: {e!r}")
       await sts.edit(f"Please Make Your [Userbot](t.me/{_bot['username']}) Admin In Target Chat With Full Permissions")
       return await bot.stop()
   MESSAGES = []
   DUPLICATE = []
   total=0
   deleted=0
   temp.lock[user_id] = True
   try:
     await sts.edit(Translation.DUPLICATE_TEXT.format(total, deleted, "Pʀᴏɢʀᴇꜱꜱɪɴɢ"), reply_markup=CANCEL_BTN)
     # Instead of search_messages, loop through IDs
     for msg_id in range(1, last_msg_id + 1):
         if temp.CANCEL.get(user_id) == True:
             await sts.edit(Translation.DUPLICATE_TEXT.format(total, deleted, "Cᴀɴᴄᴇʟʟᴇᴅ"), reply_markup=COMPLETED_BTN)
             try:
                 await db.add_unequify_record(user_id, deleted)
             except Exception:
                 pass
             return await bot.stop()
         await asyncio.sleep(0.8)
         try:
             message = await bot.get_messages(chat_id, msg_id)
         except FloodWait as e:
             await asyncio.sleep(e.value)  # wait required time
             message = await bot.get_messages(chat_id, msg_id)
         except Exception:
             continue  # skip if deleted/unavailable
         
         if not message or not message.document:
             continue
         
         file = message.document
         file_id = file.file_unique_id 
         if file_id in MESSAGES:
             DUPLICATE.append(message.id)
         else:
             MESSAGES.append(file_id)
         
         total += 1
         if total % 1000 == 0:
             await sts.edit(Translation.DUPLICATE_TEXT.format(total, deleted, "Pʀᴏɢʀᴇꜱꜱɪɴɢ"), reply_markup=CANCEL_BTN)
         
         if len(DUPLICATE) >= 100:
             await bot.delete_messages(chat_id, DUPLICATE)
             deleted += len(DUPLICATE)
             await sts.edit(Translation.DUPLICATE_TEXT.format(total, deleted, "Pʀᴏɢʀᴇꜱꜱɪɴɢ"), reply_markup=CANCEL_BTN)
             DUPLICATE = []
     
     if DUPLICATE:
         await bot.delete_messages(chat_id, DUPLICATE)
         deleted += len(DUPLICATE)
   except Exception as e:
       logger.error(f"[unequify {user_id}] error: {e!r}", exc_info=True)
       temp.lock[user_id] = False 
       await sts.edit(f"**Error**\n\n`{e}`")
       return await bot.stop()
   temp.lock[user_id] = False
   try:
       await db.add_unequify_record(user_id, deleted)
   except Exception:
       pass
   await sts.edit(Translation.DUPLICATE_TEXT.format(total, deleted, "Cᴏᴍᴩʟᴇᴛᴇᴅ"), reply_markup=COMPLETED_BTN)
   await bot.stop()
