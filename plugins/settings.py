import io
import time
import asyncio 
import html
from database import db
from config import Config
from translation import Translation
from pyrogram import Client, filters
from .test import get_configs, update_configs, CLIENT, parse_buttons
from .taskcfg import get_task_cfg, set_task_option, reset_task, MAX_SLOTS, TASK_KEYS, TYPE_KEYS
from .regix import user_tids, task_no
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

CLIENT = CLIENT()



@Client.on_message(filters.private & filters.command(['settings']))
async def settings(client, message):
    text="<b>Cʜᴀɴɢᴇ Yᴏᴜʀ Sᴇᴛᴛɪɴɢꜱ Aꜱ Pᴇʀ Yᴏᴜʀ Nᴇᴇᴅꜱ! ❄️</b>"
    await message.reply_text(
        text=text,
        reply_markup=main_buttons(),
        quote=True
    )
    


    
@Client.on_callback_query(filters.regex(r'^settings'))
async def settings_query(bot, query):
  user_id = query.from_user.id
  i, type = query.data.split("#")
  buttons = [[InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data="settings#main")]]
  
  if type=="main":
     await query.message.edit_text(
       "<b>Cʜᴀɴɢᴇ Yᴏᴜʀ Sᴇᴛᴛɪɴɢꜱ Aꜱ Pᴇʀ Yᴏᴜʀ Nᴇᴇᴅꜱ! ❄️</b>",
       reply_markup=main_buttons())
       
  elif type=="bots":
     buttons = [] 
     _bot = await db.get_bot(user_id)
     if _bot is not None:
        buttons.append([InlineKeyboardButton(_bot['name'],
                         callback_data=f"settings#editbot")])
     else:
        buttons.append([InlineKeyboardButton('⨁ Aᴅᴅ Bᴏᴛ ⨁', 
                         callback_data="settings#addbot")])
        buttons.append([InlineKeyboardButton('⨁ Aᴅᴅ Uꜱᴇʀ Bᴏᴛ ⨁', 
                         callback_data="settings#adduserbot")])
     buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                      callback_data="settings#main")])
     await query.message.edit_text(
       "<b><u>Mʏ Bᴏᴛꜱ</u></b>\n\nYᴏᴜ Cᴀɴ Mᴀɴᴀɢᴇ Yᴏᴜʀ Bᴏᴛꜱ Iɴ Hᴇʀᴇ \nAᴅᴅ Tʜɪꜱ Bᴏᴛ Tᴀʀɢᴇᴛ Cʜᴀᴛ ᴀɴᴅ Sᴏᴜʀᴄᴇ Cʜᴀᴛ ✨",
       reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="addbot":
     await query.message.delete()
     bot = await CLIENT.add_bot(bot, query)
     if bot != True: return
     await query.message.reply_text(
        "<b>Bᴏᴛ Tᴏᴋᴇɴ Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Aᴅᴅᴇᴅ Tᴏ Dᴀᴛᴀʙᴀꜱᴇ ✓</b>",
        reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="adduserbot":
     await query.message.delete()
     user = await CLIENT.add_session(bot, query)
     if user != True: return
     await query.message.reply_text(
        "<b>Sᴇꜱꜱɪᴏɴ Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Aᴅᴅᴇᴅ Tᴏ Dᴀᴛᴀʙᴀꜱᴇ ✓</b>",
        reply_markup=InlineKeyboardMarkup(buttons))
      
  elif type=="channels":
     buttons = []
     channels = await db.get_user_channels(user_id)
     for channel in channels:
        buttons.append([InlineKeyboardButton(f"⁕ {channel['title']}",
                         callback_data=f"settings#editchannels_{channel['chat_id']}")])
     buttons.append([InlineKeyboardButton('⨁ Aᴅᴅ Cʜᴀɴɴᴇʟ ⨁', 
                      callback_data="settings#addchannel")])
     buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                      callback_data="settings#main")])
     await query.message.edit_text( 
       "<b><u>Mʏ Cʜᴀɴɴᴇʟꜱ</u></b>\n\nYᴏᴜ Cᴀɴ Mᴀɴᴀɢᴇ Yᴏᴜʀ Tᴀʀɢᴇᴛ Cʜᴀᴛꜱ Iɴ Hᴇʀᴇ!",
       reply_markup=InlineKeyboardMarkup(buttons))
   
  elif type=="addchannel":  
     await query.message.delete()
     try:
         text = await bot.send_message(user_id, "<b><u>Sᴇᴛ Tᴀʀɢᴇᴛ Cʜᴀᴛ</u></b>\n\nFᴏʀᴡᴀʀᴅ A Mᴇꜱꜱᴀɢᴇ Fʀᴏᴍ Yᴏᴜʀ Tᴀʀɢᴇᴛ Cʜᴀᴛ\n/cancel - To Cancel This Process")
         chat_ids = await bot.listen(chat_id=user_id, timeout=300)
         if chat_ids.text=="/cancel":
            await chat_ids.delete()
            return await text.edit_text(
                  "Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !",
                  reply_markup=InlineKeyboardMarkup(buttons))
         elif not chat_ids.forward_date:
            await chat_ids.delete()
            return await text.edit_text("Tʜɪꜱ Iꜱ Nᴏᴛ A Fᴏʀᴡᴀʀᴅᴇᴅ Mᴇꜱꜱᴀɢᴇ!")
         else:
            chat_id = chat_ids.forward_from_chat.id
            title = chat_ids.forward_from_chat.title
            username = chat_ids.forward_from_chat.username
            username = "@" + username if username else "private"
         chat = await db.add_channel(user_id, chat_id, title, username)
         await chat_ids.delete()
         await text.edit_text(
            "Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓" if chat else "Tʜɪꜱ Cʜᴀɴɴᴇʟ Iꜱ Aʟʀᴇᴀᴅʏ Aᴅᴅᴇᴅ",
            reply_markup=InlineKeyboardMarkup(buttons))
     except asyncio.exceptions.TimeoutError:
         await text.edit_text('Pʀᴏᴄᴇꜱꜱ Hᴀꜱ Bᴇᴇɴ Cᴀɴᴄᴇʟʟᴇᴅ Aᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ Dᴜᴇ Tᴏ Nᴏ Rᴇꜱᴩᴏɴꜱᴇ!', reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="editbot": 
     bot = await db.get_bot(user_id)
     TEXT = Translation.BOT_DETAILS if bot['is_bot'] else Translation.USER_DETAILS
     buttons = [[InlineKeyboardButton('⛒ Rᴇᴍᴏᴠᴇ ⛒', callback_data=f"settings#removebot")
               ],
               [InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data="settings#bots")]]
     await query.message.edit_text(
        TEXT.format(bot['name'], bot['id'], bot['username']),
        reply_markup=InlineKeyboardMarkup(buttons))
                                             
  elif type=="removebot":
     await db.remove_bot(user_id)
     await query.message.edit_text(
        "Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
        reply_markup=InlineKeyboardMarkup(buttons))
                                             
  elif type.startswith("editchannels"): 
     chat_id = type.split('_')[1]
     chat = await db.get_channel_details(user_id, chat_id)
     buttons = [[InlineKeyboardButton('⛒ Rᴇᴍᴏᴠᴇ ⛒', callback_data=f"settings#removechannel_{chat_id}")
               ],
               [InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data="settings#channels")]]
     await query.message.edit_text(
        f"<b><u>📄 Cʜᴀɴɴᴇʟ Dᴇᴛᴀɪʟꜱ</b></u>\n\n<b>Tɪᴛʟᴇ :</b> <code>{chat['title']}</code>\n<b>Cʜᴀɴɴᴇʟ ID :</b> <code>{chat['chat_id']}</code>\n<b>Uꜱᴇʀɴᴀᴍᴇ :</b> {chat['username']}",
        reply_markup=InlineKeyboardMarkup(buttons))
                                             
  elif type.startswith("removechannel"):
     chat_id = type.split('_')[1]
     await db.remove_channel(user_id, chat_id)
     await query.message.edit_text(
        "Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
        reply_markup=InlineKeyboardMarkup(buttons))
                               
  elif type=="caption":
     buttons = []
     data = await get_configs(user_id)
     caption = data['caption']
     if caption is None:
        buttons.append([InlineKeyboardButton('⨁ Aᴅᴅ Cᴀᴩᴛɪᴏɴ ⨁', 
                      callback_data="settings#addcaption")])
     else:
        buttons.append([InlineKeyboardButton('↳ Sᴇᴇ Cᴀᴩᴛɪᴏɴ', 
                      callback_data="settings#seecaption")])
        buttons[-1].append(InlineKeyboardButton('↳ Dᴇʟᴇᴛᴇ Cᴀᴩᴛɪᴏɴ', 
                      callback_data="settings#deletecaption"))
     buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                      callback_data="settings#main")])
     await query.message.edit_text(
        "<b><u>Custom Caption</b></u>\n\nYou Can Set A Custom Caption To Videos And Documents. Normaly Use Its Default Caption\n\n<b><u>Available Fillings :</b></u>\n\n<code>{filename}</code> : Filename\n<code>{size}</code> : File Size\n<code>{duration}</code> : File Duration\n<code>{lang}</code> : Language (only if the file name has one)\n<code>{caption}</code> : Default Caption",
        reply_markup=InlineKeyboardMarkup(buttons))
                               
  elif type=="seecaption":   
     data = await get_configs(user_id)
     buttons = [[InlineKeyboardButton('↳ Eᴅɪᴛ Cᴀᴩᴛɪᴏɴ', 
                  callback_data="settings#addcaption")
               ],[
               InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                 callback_data="settings#caption")]]
     await query.message.edit_text(
        f"<b><u>Your Custom Caption</b></u>\n\n<code>{data['caption']}</code>",
        reply_markup=InlineKeyboardMarkup(buttons))
    
  elif type=="deletecaption":
     await update_configs(user_id, 'caption', None)
     await query.message.edit_text(
        "Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
        reply_markup=InlineKeyboardMarkup(buttons))
                              
  elif type=="addcaption":
     await query.message.delete()
     try:
         text = await bot.send_message(query.message.chat.id, "Send your custom caption\n/cancel - <code>cancel this process</code>")
         caption = await bot.listen(chat_id=user_id, timeout=300)
         if caption.text=="/cancel":
            await caption.delete()
            return await text.edit_text(
                  "Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !",
                  reply_markup=InlineKeyboardMarkup(buttons))
         try:
            caption.text.format(filename='', size='', duration='', lang='', caption='')
         except KeyError as e:
            await caption.delete()
            return await text.edit_text(
               f"Wrong Filling {e} Used In Your Caption. Change It",
               reply_markup=InlineKeyboardMarkup(buttons))
         await update_configs(user_id, 'caption', caption.text)
         await caption.delete()
         await text.edit_text(
            "Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
            reply_markup=InlineKeyboardMarkup(buttons))
     except asyncio.exceptions.TimeoutError:
         await text.edit_text('Process Has Been Automatically Cancelled', reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="button":
     buttons = []
     button = (await get_configs(user_id))['button']
     if button is None:
        buttons.append([InlineKeyboardButton('⨁ Aᴅᴅ Bᴜᴛᴛᴏɴ ⨁', 
                      callback_data="settings#addbutton")])
     else:
        buttons.append([InlineKeyboardButton('↳ Sᴇᴇ Bᴜᴛᴛᴏɴ', 
                      callback_data="settings#seebutton")])
        buttons[-1].append(InlineKeyboardButton('↳ Rᴇᴍᴏᴠᴇ Bᴜᴛᴛᴏɴ ', 
                      callback_data="settings#deletebutton"))
     buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                      callback_data="settings#main")])
     await query.message.edit_text(
        "<b><u>Cᴜꜱᴛᴏᴍ Bᴜᴛᴛᴏɴ</b></u>\n\nYᴏᴜ Cᴀɴ Sᴇᴛ Aɴ Iɴʟɪɴᴇ Bᴜᴛᴛᴏɴ To Mᴇꜱꜱᴀɢᴇꜱ Wʜɪᴄʜ Wɪʟʟ Bᴇ Fᴏʀᴡᴀʀᴅᴇᴅ.\n\n<b><u>Fᴏʀᴍᴀᴛ :</b></u>\n`[Mᴏᴅ Mᴏᴠɪᴇᴢ x][buttonurl:https://t.me/Mod_Moviez_X]`\n",
        reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="addbutton":
     await query.message.delete()
     try:
         txt = await bot.send_message(user_id, text="**Send your custom button.\n\nFORMAT:**\n`[forward bot][buttonurl:https://t.me/KR_Forward_Bot]`\n")
         ask = await bot.listen(chat_id=user_id, timeout=300)
         button = parse_buttons(ask.text.html)
         if not button:
            await ask.delete()
            return await txt.edit_text("Iɴᴠᴀʟɪᴅ Bᴜᴛᴛᴏɴ ⛒")
         await update_configs(user_id, 'button', ask.text.html)
         await ask.delete()
         await txt.edit_text("Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Bᴜᴛᴛᴏɴ Aᴅᴅᴇᴅ ✓",
            reply_markup=InlineKeyboardMarkup(buttons))
     except asyncio.exceptions.TimeoutError:
         await txt.edit_text('Process Has Been Automatically Cancelled', reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="seebutton":
      button = (await get_configs(user_id))['button']
      button = parse_buttons(button, markup=False)
      button.append([InlineKeyboardButton("⇇ Bᴀᴄᴋ", "settings#button")])
      await query.message.edit_text(
         "**Your Custom Button**",
         reply_markup=InlineKeyboardMarkup(button))
      
  elif type=="deletebutton":
     await update_configs(user_id, 'button', None)
     await query.message.edit_text(
        "Successfully Button Deleted",
        reply_markup=InlineKeyboardMarkup(buttons))
   
  elif type=="database":
     buttons = []
     db_uri = (await get_configs(user_id))['db_uri']
     if db_uri is None:
        buttons.append([InlineKeyboardButton('⨁ Add URL ⨁', 
                      callback_data="settings#addurl")])
     else:
        buttons.append([InlineKeyboardButton('↳ See URL', 
                      callback_data="settings#seeurl")])
        buttons[-1].append(InlineKeyboardButton('↳ Remove URL', 
                      callback_data="settings#deleteurl"))
     buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                      callback_data="settings#main")])
     await query.message.edit_text(
        "<b><u>Database</u></b>\n\nDatabase Is Required For Store Your Duplicate Messages Permenant. Other Wise Stored Duplicate Media May Be Disappeared When After Bot Restart.",
        reply_markup=InlineKeyboardMarkup(buttons))

  elif type=="addurl":
     await query.message.delete()
     uri = await bot.ask(user_id, "<b>please send your mongodb url.</b>\n\n<i>get your Mongodb url from [here](https://mongodb.com)</i>", disable_web_page_preview=True)
     if uri.text=="/cancel":
        return await uri.reply_text(
                  "Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !",
                  reply_markup=InlineKeyboardMarkup(buttons))
     if not uri.text.startswith("mongodb+srv://") and not uri.text.endswith("majority"):
        return await uri.reply("Iɴᴠᴀʟɪᴅ MᴏɴɢᴏDB Uʀʟ ⛒, Aᴠᴏᴏᴅ '/' Iɴ Eɴᴅ Iꜰ Tʜᴇʀᴇ Iᴛ Iꜱ Aᴠᴀɪʟᴀʙʟᴇ",
                   reply_markup=InlineKeyboardMarkup(buttons))
     await update_configs(user_id, 'db_uri', uri.text)
     await uri.reply("Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Dᴀᴛᴀʙᴀꜱᴇ Uʀʟ Aᴅᴅᴇᴅ ✓",
             reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type=="seeurl":
     db_uri = (await get_configs(user_id))['db_uri']
     await query.answer(f"Dᴀᴛᴀʙᴀꜱᴇ Uʀʟ : {db_uri}", show_alert=True)
  
  elif type=="deleteurl":
     await update_configs(user_id, 'db_uri', None)
     await query.message.edit_text(
        "Successfully Your Database URL Deleted",
        reply_markup=InlineKeyboardMarkup(buttons))
      
  elif type=="filters":
     text, markup = await task_chooser(user_id)
     await query.message.edit_text(text, reply_markup=markup)

  elif type=="cover":
     text, markup = await cover_page(user_id)
     await query.message.edit_text(text, reply_markup=markup)

  elif type=="removecover":
     await db.del_cover(user_id)
     await update_configs(user_id, 'has_cover', False)
     text, markup = await cover_page(user_id)
     await query.message.edit_text(text, reply_markup=markup)

  elif type=="addcover":
     await query.message.delete()
     back = InlineKeyboardMarkup([[InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data="settings#cover")]])
     try:
         ask = await bot.send_message(user_id, "<b><u>Sᴇᴛ Vɪᴅᴇᴏ Cᴏᴠᴇʀ</u></b>\n\nSend the image you want as cover of your videos (send it as a photo).\n/cancel - To Cancel This Process")
         msg = await bot.listen(chat_id=user_id, timeout=300)
         if msg.text=="/cancel":
            await msg.delete()
            return await ask.edit_text("Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !", reply_markup=back)
         doc = msg.document if (msg.document and str(msg.document.mime_type or '').startswith('image/')) else None
         if not msg.photo and not doc:
            await msg.delete()
            return await ask.edit_text("This is not an image. Send the cover as a photo.", reply_markup=back)
         if (doc.file_size if doc else 0) > 10 * 1024 * 1024:
            await msg.delete()
            return await ask.edit_text("The image is too big (more than 10 MB).", reply_markup=back)
         data = await bot.download_media(msg, in_memory=True)
         data = data.getvalue() if hasattr(data, 'getvalue') else None
         if not data:
            return await ask.edit_text("Could not read the image. Try again.", reply_markup=back)
         await db.set_cover(user_id, data)
         await update_configs(user_id, 'has_cover', True)
         await update_configs(user_id, 'cover_ver', int(time.time()))
         await msg.delete()
         await ask.edit_text(f"Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Sᴀᴠᴇᴅ ✓  ({len(data) // 1024} KB)\n\nYour videos are forwarded with this cover.", reply_markup=back)
     except asyncio.exceptions.TimeoutError:
         await ask.edit_text('Pʀᴏᴄᴇꜱꜱ Hᴀꜱ Bᴇᴇɴ Cᴀɴᴄᴇʟʟᴇᴅ Aᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ Dᴜᴇ Tᴏ Nᴏ Rᴇꜱᴩᴏɴꜱᴇ!', reply_markup=back)

  elif type=="defaultfilters":
     await query.message.edit_text(DEFAULT_TEXT, reply_markup=await filters_buttons(user_id))

  elif type.startswith("taskfilters_"):
     slot = int(type.split('_')[1])
     await query.message.edit_text(await task_text(user_id, slot), reply_markup=await filters_buttons(user_id, slot))

  elif type.startswith("tfilter-"):            # a switch on the page of one task
     _, slot, key, value = type.split('-')
     if not slot.isdigit() or not (1 <= int(slot) <= MAX_SLOTS) or key not in TASK_KEYS + TYPE_KEYS:
        return await query.answer("Old button", show_alert=True)
     await set_task_option(user_id, int(slot), key, value != "True")
     await query.edit_message_reply_markup(reply_markup=await filters_buttons(user_id, int(slot)))

  elif type.startswith("resettask_"):
     slot = int(type.split('_')[1])
     await reset_task(user_id, slot)
     await query.answer(f"Task {slot} filters are back to the default settings", show_alert=True)
     await query.message.edit_text(await task_text(user_id, slot), reply_markup=await filters_buttons(user_id, slot))

  elif type.partition('_')[0] in ("hdtcdump", "addhdtcdump", "removehdtcdump"):
     action, _, slot = type.partition('_')
     slot = int(slot) if slot.isdigit() else None          # None = the default settings
     if action=="hdtcdump":
        text, markup = await hdtc_dump_page(user_id, slot)
        await query.message.edit_text(text, reply_markup=markup)
     elif action=="removehdtcdump":
        await save_dump(user_id, slot, None)
        await query.message.edit_text(
           "Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
           reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data=dump_cb('hdtcdump', slot))]]))
     else:
        await query.message.delete()
        back = InlineKeyboardMarkup([[InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data=dump_cb('hdtcdump', slot))]])
        try:
            text = await bot.send_message(user_id, f"<b><u>Sᴇᴛ HDTC Dᴜᴍᴩ Cʜᴀɴɴᴇʟ{f' (Tᴀꜱᴋ {slot})' if slot else ''}</u></b>\n\nFᴏʀᴡᴀʀᴅ A Mᴇꜱꜱᴀɢᴇ Fʀᴏᴍ Yᴏᴜʀ HDTC Dᴜᴍᴩ Cʜᴀɴɴᴇʟ\n/cancel - To Cancel This Process")
            chat_ids = await bot.listen(chat_id=user_id, timeout=300)
            if chat_ids.text=="/cancel":
               await chat_ids.delete()
               return await text.edit_text("Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !", reply_markup=back)
            chat = getattr(chat_ids, 'forward_from_chat', None)
            if not chat_ids.forward_date or not chat:
               await chat_ids.delete()
               return await text.edit_text("Tʜɪꜱ Iꜱ Nᴏᴛ A Fᴏʀᴡᴀʀᴅᴇᴅ Mᴇꜱꜱᴀɢᴇ Fʀᴏᴍ A Cʜᴀɴɴᴇʟ!", reply_markup=back)
            await save_dump(user_id, slot, {'chat_id': chat.id, 'title': chat.title})
            await chat_ids.delete()
            await text.edit_text("Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓\n\nMᴀᴋᴇ Sᴜʀᴇ Yᴏᴜʀ Bᴏᴛ / UꜱᴇʀBᴏᴛ Iꜱ Aᴅᴍɪɴ Iɴ Tʜɪꜱ Cʜᴀɴɴᴇʟ.", reply_markup=back)
        except asyncio.exceptions.TimeoutError:
            await text.edit_text('Pʀᴏᴄᴇꜱꜱ Hᴀꜱ Bᴇᴇɴ Cᴀɴᴄᴇʟʟᴇᴅ Aᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ Dᴜᴇ Tᴏ Nᴏ Rᴇꜱᴩᴏɴꜱᴇ!', reply_markup=back)

  elif type=="nextfilters":
     await query.edit_message_reply_markup( 
        reply_markup=await next_filters_buttons(user_id))
   
  elif type.startswith("updatefilter"):
     i, key, value = type.split('-')
     if value=="True":
        await update_configs(user_id, key, False)
     else:
        await update_configs(user_id, key, True)
     if key in ['poll', 'protect']:
        return await query.edit_message_reply_markup(
           reply_markup=await next_filters_buttons(user_id)) 
     await query.edit_message_reply_markup(
        reply_markup=await filters_buttons(user_id))
   
  elif type == "delay" or type.startswith("setdelay"):
    if type.startswith("setdelay"):
       await update_configs(user_id, 'delay', int(type.split('-')[1]))
    await query.message.edit_text(
       delay_text((await get_configs(user_id)).get('delay')),
       reply_markup=delay_buttons())

  elif type.startswith("file_size"):
    settings = await get_configs(user_id)
    size = settings.get('file_size', 0)
    i, limit = size_limit(settings['size_limit'])
    await query.message.edit_text(
       f'<b><u>Sɪᴢᴇ Lɪᴍɪᴛ</u></b>\n\nYᴏᴜ Cᴀɴ Sᴇᴛ Fɪʟᴇ Sɪᴢᴇ Lɪᴍɪᴛ To Fᴏᴡᴀʀᴅ\n\nSᴛᴀᴛᴜꜱ : Fɪʟᴇꜱ Wɪᴛʜ {limit} `{size} ᴍʙ` Wɪʟʟ Bᴇ Fᴏʀᴡᴀʀᴅ',
       reply_markup=size_button(size))
  
  elif type.startswith("update_size"):
    size = int(query.data.split('-')[1])
    if 0 < size > 2000:
      return await query.answer("Size Limit Exceeded", show_alert=True)
    await update_configs(user_id, 'file_size', size)
    i, limit = size_limit((await get_configs(user_id))['size_limit'])
    await query.message.edit_text(
       f'<b><u>Sɪᴢᴇ Lɪᴍɪᴛ</u></b>\n\nYᴏᴜ Fᴏᴡᴀʀᴅ Tᴏ Fᴏᴡᴀʀᴅ\n\nSᴛᴀᴛᴜꜱ : Fɪʟᴇꜱ Wɪᴛʜ {limit} `{size} ᴍʙ` Wɪʟʟ Bᴇ Fᴏʀᴡᴀʀᴅ',
       reply_markup=size_button(size))
  
  elif type.startswith('update_limit'):
    i, limit, size = type.split('-')
    limit, sts = size_limit(limit)
    await update_configs(user_id, 'size_limit', limit) 
    await query.message.edit_text(
       f'<b><u>Size Limit</u></b>\n\nYou Can Set File Size Limit To Forward\n\nStatus : Files With {sts} `{size} MB` Will Forward',
       reply_markup=size_button(int(size)))
      
  elif type == "add_extension":
    await query.message.delete() 
    ext = await bot.ask(user_id, text="Please Send Your Extensions (Seperete By Space)")
    if ext.text == '/cancel':
       return await ext.reply_text(
                  "Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !",
                  reply_markup=InlineKeyboardMarkup(buttons))
    extensions = ext.text.split(" ")
    extension = (await get_configs(user_id))['extension']
    if extension:
        for extn in extensions:
            extension.append(extn)
    else:
        extension = extensions
    await update_configs(user_id, 'extension', extension)
    await ext.reply_text(
        f"Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
        reply_markup=InlineKeyboardMarkup(buttons))
      
  elif type == "get_extension":
    extensions = (await get_configs(user_id))['extension']
    btn = extract_btn(extensions)
    btn.append([InlineKeyboardButton('⨁ Add ⨁', 'settings#add_extension')])
    btn.append([InlineKeyboardButton('Remove All', 'settings#rmve_all_extension')])
    btn.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 'settings#main')])
    await query.message.edit_text(
        text='<b><u>Extensions</u></b>\n\nFiles With These Extiontions Will Not Forward',
        reply_markup=InlineKeyboardMarkup(btn))
  
  elif type == "rmve_all_extension":
    await update_configs(user_id, 'extension', None)
    await query.message.edit_text(text="Successfully Deleted",
                                   reply_markup=InlineKeyboardMarkup(buttons))
  elif type == "add_keyword":
    await query.message.delete()
    ask = await bot.ask(user_id, text="Please Send The Keywords (Seperete By Space)")
    if ask.text == '/cancel':
       return await ask.reply_text(
                  "Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ !",
                  reply_markup=InlineKeyboardMarkup(buttons))
    keywords = ask.text.split(" ")
    keyword = (await get_configs(user_id))['keywords']
    if keyword:
        for word in keywords:
            keyword.append(word)
    else:
        keyword = keywords
    await update_configs(user_id, 'keywords', keyword)
    await ask.reply_text(
        f"Sᴜᴄᴄᴇꜱꜱꜰᴜʟʏ Uᴩᴅᴀᴛᴇᴅ ✓",
        reply_markup=InlineKeyboardMarkup(buttons))
  
  elif type == "get_keyword":
    keywords = (await get_configs(user_id))['keywords']
    btn = extract_btn(keywords)
    btn.append([InlineKeyboardButton('⨁ Aᴅᴅ ⨁', 'settings#add_keyword')])
    btn.append([InlineKeyboardButton('Rᴇᴍᴏᴠᴇ Aʟʟ', 'settings#rmve_all_keyword')])
    btn.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', 'settings#main')])
    await query.message.edit_text(
        text='<b><u>Keywords</u></b>\n\nFile With These Keywords In File Name Will Forwad',
        reply_markup=InlineKeyboardMarkup(btn))
      
  elif type == "rmve_all_keyword":
    await update_configs(user_id, 'keywords', None)
    await query.message.edit_text(text="Successfully Deleted",
                                   reply_markup=InlineKeyboardMarkup(buttons))
  elif type.startswith("alert"):
    alert = type.split('_')[1]
    await query.answer(alert, show_alert=True)
      
def main_buttons():
  buttons = [[
       InlineKeyboardButton('⚹ Bᴏᴛꜱ',
                    callback_data=f'settings#bots'),
       InlineKeyboardButton('Cʜᴀɴɴᴇʟꜱ ⚹',
                    callback_data=f'settings#channels')
       ],[
       InlineKeyboardButton('⚹ Cᴀᴩᴛɪᴏɴ',
                    callback_data=f'settings#caption'),
       InlineKeyboardButton('MᴏɴɢᴏDB ⚹',
                    callback_data=f'settings#database')
       ],[
       InlineKeyboardButton('⚹ Fɪʟᴛᴇʀꜱ',
                    callback_data=f'settings#filters'),
       InlineKeyboardButton('Bᴜᴛᴛᴏɴ ⚹',
                    callback_data=f'settings#button')
       ],[
       InlineKeyboardButton('🖼 Vɪᴅᴇᴏ Cᴏᴠᴇʀ',
                    callback_data='settings#cover'),
       InlineKeyboardButton('Mʏ Sᴛᴀᴛꜱ 📈',
                    callback_data='mystats')
       ],[
       InlineKeyboardButton('⛭ Exᴛʀꜱ Sᴇᴛᴛɪɴɢꜱ ⛭',
                    callback_data='settings#nextfilters')
       ],[      
       InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='back')
       ]]
  return InlineKeyboardMarkup(buttons)

def delay_text(delay):
   now = f"{delay} seconds" if delay else "Auto (1 second for a bot, 10 seconds for a userbot)"
   return ("<b><u>Dᴇʟᴀʏ</u></b>\n\nTime the bot waits between two files.\n"
           "A longer delay helps if Telegram makes the bot wait (flood wait). It is used by /forward and /autoforward.\n\n"
           f"Now : <b>{now}</b>")

def delay_buttons():
   def b(label, value):
      return InlineKeyboardButton(label, callback_data=f'settings#setdelay-{value}')
   return InlineKeyboardMarkup([
      [b('Auto', 0), b('2 s', 2), b('3 s', 3)],
      [b('5 s', 5), b('10 s', 10), b('15 s', 15)],
      [b('20 s', 20), b('30 s', 30), b('60 s', 60)],
      [InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='settings#main')]])

def size_limit(limit):
   if str(limit) == "None":
      return None, ""
   elif str(limit) == "True":
      return True, "more than"
   else:
      return False, "less than"

def extract_btn(datas):
    i = 0
    btn = []
    if datas:
       for data in datas:
         if i >= 5:
            i = 0
         if i == 0:
            btn.append([InlineKeyboardButton(data, f'settings#alert_{data}')])
            i += 1
            continue
         elif i > 0:
            btn[-1].append(InlineKeyboardButton(data, f'settings#alert_{data}'))
            i += 1
    return btn 

def size_button(size):
  buttons = [[
       InlineKeyboardButton('+',
                    callback_data=f'settings#update_limit-True-{size}'),
       InlineKeyboardButton('=',
                    callback_data=f'settings#update_limit-None-{size}'),
       InlineKeyboardButton('-',
                    callback_data=f'settings#update_limit-False-{size}')
       ],[
       InlineKeyboardButton('+1',
                    callback_data=f'settings#update_size-{size + 1}'),
       InlineKeyboardButton('-1',
                    callback_data=f'settings#update_size_-{size - 1}')
       ],[
       InlineKeyboardButton('+5',
                    callback_data=f'settings#update_size-{size + 5}'),
       InlineKeyboardButton('-5',
                    callback_data=f'settings#update_size_-{size - 5}')
       ],[
       InlineKeyboardButton('+10',
                    callback_data=f'settings#update_size-{size + 10}'),
       InlineKeyboardButton('-10',
                    callback_data=f'settings#update_size_-{size - 10}')
       ],[
       InlineKeyboardButton('+50',
                    callback_data=f'settings#update_size-{size + 50}'),
       InlineKeyboardButton('-50',
                    callback_data=f'settings#update_size_-{size - 50}')
       ],[
       InlineKeyboardButton('+100',
                    callback_data=f'settings#update_size-{size + 100}'),
       InlineKeyboardButton('-100',
                    callback_data=f'settings#update_size_-{size - 100}')
       ],[
       InlineKeyboardButton('↩ Back',
                    callback_data="settings#main")
     ]]
  return InlineKeyboardMarkup(buttons)
       
DEFAULT_TEXT = ("<b><u>Dᴇꜰᴀᴜʟᴛ Fɪʟᴛᴇʀꜱ</u></b>\n\n"
                "Used by /autoforward. A task uses these values until you change them on its own page.\n\n"
                "🎬 HDTC / 📀 PreDVD : ✅ = forward those files, ❌ = skip them\n"
                "📥 HDTC Dump : HDTC & PreDVD files go to a separate channel")

async def cover_page(user_id):
  """/settings > Video Cover: add, change or remove the cover image."""
  cfg = await get_configs(user_id)
  has = bool(cfg.get('has_cover'))
  buttons = [[InlineKeyboardButton('✏️ Cʜᴀɴɢᴇ Cᴏᴠᴇʀ' if has else '⨁ Aᴅᴅ Cᴏᴠᴇʀ ⨁', callback_data='settings#addcover')]]
  if has:
     buttons[0].append(InlineKeyboardButton('⛒ Rᴇᴍᴏᴠᴇ ⛒', callback_data='settings#removecover'))
  buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='settings#main')])
  text = ("<b><u>🖼 Vɪᴅᴇᴏ Cᴏᴠᴇʀ</u></b>\n\n"
          "Every video that is forwarded gets your cover image. The video is not downloaded again, so the speed stays the same.\n\n"
          f"<b>Cᴏᴠᴇʀ :</b> {'✅ Set' if has else '❌ Not Set'}\n\n"
          "° It works for /forward (copy mode) and /autoforward. With Forward Tag the original cover stays\n"
          "° Only files sent as video get a cover, not videos sent as a file / document\n"
          "° Switch it off for one task in Filters > Task > Video Cover")
  return text, InlineKeyboardMarkup(buttons)

def dump_cb(action, slot):
  """Callback of the HDTC dump pages: with _N for Task N, without for the default settings."""
  return f'settings#{action}_{slot}' if slot else f'settings#{action}'

async def save_dump(user_id, slot, value):
  if slot:
     await set_task_option(user_id, slot, 'hdtc_dump', value)
  else:
     await update_configs(user_id, 'hdtc_dump', value)

def _dump_name(dump):
  dump = dump or {}
  return html.escape(str(dump.get('title') or dump['chat_id'])) if dump.get('chat_id') else None

async def task_chooser(user_id):
  """/settings > Filters: pick the task whose filters you want to set."""
  running = {task_no(t) for t in user_tids(user_id)}
  lines, buttons = [], []
  for n in range(1, MAX_SLOTS + 1):
     cfg = await get_task_cfg(user_id, n)
     dump = _dump_name(cfg.get('hdtc_dump'))
     lines.append(f"<b>Tᴀꜱᴋ {n}</b> {'🟢' if n in running else '⚪'}  🎬 {'✅' if cfg.get('hdtc', True) else '❌'}  📀 {'✅' if cfg.get('predvd', True) else '❌'}  📥 {'<code>' + dump + '</code>' if dump else 'Nᴏ Dᴜᴍᴩ'}")
     buttons.append([InlineKeyboardButton(f"Tᴀꜱᴋ {n} Fɪʟᴛᴇʀꜱ" + (" 🟢" if n in running else ""), callback_data=f"settings#taskfilters_{n}")])
  buttons.append([InlineKeyboardButton('⚙️ Dᴇꜰᴀᴜʟᴛ (Aᴜᴛᴏ Fᴏʀᴡᴀʀᴅ)', callback_data='settings#defaultfilters')])
  buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='settings#main')])
  text = ("<b><u>Fɪʟᴛᴇʀꜱ Fᴏʀ Eᴀᴄʜ Tᴀꜱᴋ</u></b>\n\n"
          "Every forward runs as Task 1, 2 or 3 (see /show) and uses the filters of its task. Choose a task to set its filters.\n\n"
          + "\n".join(lines) +
          "\n\n🟢 = running now   ⚪ = free\n🎬 HDTC  📀 PreDVD  📥 HDTC dump channel")
  return text, InlineKeyboardMarkup(buttons)

async def task_text(user_id, slot):
  running = slot in {task_no(t) for t in user_tids(user_id)}
  return (f"<b><u>Tᴀꜱᴋ {slot} Fɪʟᴛᴇʀꜱ</u></b> {'🟢 running now' if running else ''}\n\n"
          f"These filters are used by the forward that runs as Task {slot}. A value you did not change is taken from the default settings.\n\n"
          "🎬 HDTC / 📀 PreDVD : ✅ = forward those files, ❌ = skip them\n"
          "📥 HDTC Dump : HDTC & PreDVD files of this task go to a separate channel")

async def hdtc_dump_page(user_id, slot=None):
  """Text and buttons of the page where the user sets the HDTC dump channel (of one task, or of the default settings)."""
  dump = (await get_task_cfg(user_id, slot)).get('hdtc_dump') or {}
  name = _dump_name(dump)
  if name:
     now = f"<code>{name}</code> (<code>{dump['chat_id']}</code>)"
     buttons = [[InlineKeyboardButton('✏️ Cʜᴀɴɢᴇ Cʜᴀɴɴᴇʟ', callback_data=dump_cb('addhdtcdump', slot)),
                 InlineKeyboardButton('⛒ Rᴇᴍᴏᴠᴇ ⛒', callback_data=dump_cb('removehdtcdump', slot))]]
  else:
     now = "<b>Nᴏᴛ Sᴇᴛ</b>"
     buttons = [[InlineKeyboardButton('⨁ Aᴅᴅ Dᴜᴍᴩ Cʜᴀɴɴᴇʟ ⨁', callback_data=dump_cb('addhdtcdump', slot))]]
  buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data=f'settings#taskfilters_{slot}' if slot else 'settings#defaultfilters')])
  who = f"Tᴀꜱᴋ {slot}" if slot else "Dᴇꜰᴀᴜʟᴛ (/autoforward)"
  text = (f"<b><u>📥 HDTC / PʀᴇDVD Dᴜᴍᴩ Cʜᴀɴɴᴇʟ</u></b>  ({who})\n\n"
          "HDTC and PreDVD files are sent to this channel instead of the normal target channel. All other files go to the target channel as usual.\n\n"
          f"<b>Dᴜᴍᴩ Cʜᴀɴɴᴇʟ :</b> {now}\n\n"
          "° Your Bot / Userbot must be admin in the dump channel\n"
          "° Keep 🎬 HDTC Files / 📀 PreDVD Files ✅ in the filters. A type that is ❌ is skipped and is not sent to the dump channel")
  return text, InlineKeyboardMarkup(buttons)

async def filters_buttons(user_id, slot=None):
  """The filter switches of Task `slot` (slot=None: the default settings)."""
  filter = await get_task_cfg(user_id, slot)
  filters = filter.get('filters') or {}
  dump_name = _dump_name(filter.get('hdtc_dump'))
  dump_label = html.unescape(dump_name)[:20] if dump_name else 'Nᴏᴛ Sᴇᴛ'
  def cb(key, value):
     return f'settings#tfilter-{slot}-{key}-{value}' if slot else f'settings#updatefilter-{key}-{value}'
  def row(label, key, value):
     return [InlineKeyboardButton(label, callback_data=cb(key, value).replace('settings#', 'settings_#', 1)),
             InlineKeyboardButton('✅' if value else '❌', callback_data=cb(key, value))]
  buttons = [
     row('🏷️ Fᴏʀᴡᴀʀᴅ Tᴀɢ', 'forward_tag', bool(filter.get('forward_tag', False))),
     row('🖍️ Tᴇxᴛ', 'text', filters.get('text', True)),
     row('📁 Dᴏᴄᴜᴍᴇɴᴛꜱ', 'document', filters.get('document', True)),
     row('🎞️ Vɪᴅᴇᴏꜱ', 'video', filters.get('video', True)),
     row('📷 Pʜᴏᴛᴏꜱ', 'photo', filters.get('photo', True)),
     row('🎧 Aᴜᴅɪᴏ', 'audio', filters.get('audio', True)),
     row('🎤 Vᴏɪᴄᴇ', 'voice', filters.get('voice', True)),
     row('🎭 Aɴɪᴍᴀᴛɪᴏɴ', 'animation', filters.get('animation', True)),
     row('🃏 Sᴛɪᴄᴋᴇʀꜱ', 'sticker', filters.get('sticker', True)),
     row('🎬 HDTC Fɪʟᴇꜱ', 'hdtc', bool(filter.get('hdtc', True))),
     row('📀 PʀᴇDVD Fɪʟᴇꜱ', 'predvd', bool(filter.get('predvd', True))),
     [InlineKeyboardButton(f'📥 HDTC Dᴜᴍᴩ : {dump_label}', callback_data=dump_cb('hdtcdump', slot))],
     row('🖼 Vɪᴅᴇᴏ Cᴏᴠᴇʀ', 'cover', bool(filter.get('cover', True))),
     row('▶️ Sᴋɪᴩ Dᴜᴩʟɪᴄᴀᴛᴇ', 'duplicate', bool(filter.get('duplicate', True))),
  ]
  if slot:
     buttons.append([InlineKeyboardButton(f'♻️ Rᴇꜱᴇᴛ Tᴀꜱᴋ {slot}', callback_data=f'settings#resettask_{slot}')])
  buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='settings#filters')])
  return InlineKeyboardMarkup(buttons)

async def next_filters_buttons(user_id):
  filter = await get_configs(user_id)
  filters = filter['filters']
  buttons = [[
       InlineKeyboardButton('📊 Pᴏʟʟ',
                    callback_data=f'settings_#updatefilter-poll-{filters["poll"]}'),
       InlineKeyboardButton('✅' if filters['poll'] else '❌',
                    callback_data=f'settings#updatefilter-poll-{filters["poll"]}')
       ],[
       InlineKeyboardButton('🔒 Sᴇᴄᴜʀᴇ Mᴇꜱꜱᴀɢᴇ',
                    callback_data=f'settings_#updatefilter-protect-{filter["protect"]}'),
       InlineKeyboardButton('✅' if filter['protect'] else '❌',
                    callback_data=f'settings#updatefilter-protect-{filter["protect"]}')
       ],[
       InlineKeyboardButton('🛑 Sɪᴢᴇ Lɪᴍɪᴛ',
                    callback_data='settings#file_size')
       ],[
       InlineKeyboardButton('⏱ Dᴇʟᴀʏ',
                    callback_data='settings#delay')
       ],[
       InlineKeyboardButton('💾 Exᴛᴇɴꜱɪᴏɴ',
                    callback_data='settings#get_extension')
       ],[
       InlineKeyboardButton('📌 Kᴇʏᴡᴏʀᴅꜱ',
                    callback_data='settings#get_keyword')
       ],[
       InlineKeyboardButton('⇇ Bᴀᴄᴋ', 
                    callback_data="settings#main")
       ]]
  return InlineKeyboardMarkup(buttons)
