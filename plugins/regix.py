import os
import re
import html as _html
import sys 
import math
import time
import asyncio 
import logging
import aiohttp
import types as _types
from .utils import STS
from database import db 
from .test import CLIENT , start_clone_bot
from config import Config, temp
from translation import Translation
from pyrogram import Client, filters, enums
#from pyropatch.utils import unpack_new_file_id
from pyrogram.errors import FloodWait, MessageNotModified, RPCError
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery, Message 

CLIENT = CLIENT()
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
TEXT = Translation.TEXT





@Client.on_callback_query(filters.regex(r'^start_public'))
async def pub_(bot, message):
    user = message.from_user.id
    temp.CANCEL[user] = False
    temp.PAUSE[user] = False
    frwd_id = message.data.split("_")[2]
    if temp.lock.get(user) and str(temp.lock.get(user))=="True":
      return await message.answer("Pʟᴇᴀꜱᴇ Wᴀɪᴛ Uɴᴛɪʟ Pʀᴇᴠɪᴏᴜꜱ Tᴀꜱᴋ Cᴏᴍᴩʟᴇᴛᴇ !", show_alert=True)
    sts = STS(frwd_id)
    if not sts.verify():
      await message.answer("Your Are Clicking On My Old Button", show_alert=True)
      return await message.message.delete()
    i = sts.get(full=True)
    if i.TO in temp.IS_FRWD_CHAT:
      return await message.answer("In Target Chat A Task Is Progressing. Please Wait Until Task Complete", show_alert=True)
    prev = _BY_USER.get(user)
    if prev and not prev.done():      # the previous forward of this user is still starting / running
      return await message.answer("Pʟᴇᴀꜱᴇ Wᴀɪᴛ Uɴᴛɪʟ Pʀᴇᴠɪᴏᴜꜱ Tᴀꜱᴋ Cᴏᴍᴩʟᴇᴛᴇ !", show_alert=True)
    m = await msg_edit(message.message, "Verifying Your Data's, Please Wait.")
    start_task(user, run_with_retry(user, frwd_id, m))   # runs in the background: a forward that lasts hours must not hold one of the bot's workers


_TASKS = set()
_BY_USER = {}   # user id -> the background task of his forward

def start_task(user, coro):
    """Run a long job in the background. If it ends with an unexpected error the user is not left locked."""
    task = asyncio.create_task(coro)
    _TASKS.add(task)
    _BY_USER[user] = task
    def done(t):
        _TASKS.discard(t)
        if not t.cancelled() and t.exception():
            logger.error(f"Forward of user {user} ended with an error: {t.exception()!r}")
            temp.lock[user] = False
    task.add_done_callback(done)
    return task


async def run_forward(user, frwd_id, m, resumed=False):
    """Runs one forward. resumed=True -> continuing a saved forward after a bot restart."""
    sts = STS(frwd_id)
    i = sts.get(full=True)
    _bot, caption, forward_tag, data, protect, button = await sts.get_data(user)
    batch_mode = bool(forward_tag or TURBO_MODE)    # 100 files per request (with tag = forward-tag mode, without tag = turbo)
    cfg = await db.get_configs(user)
    if not _bot:
      if resumed:
         await db.del_fwd_job(user)   # no bot any more: nothing to continue with
      return await msg_edit(m, "You Didn't Added Any Bot. Please Add A Bot Using /settings !", wait=True)
    try:
      client = await start_clone_bot(CLIENT.client(_bot))
      temp.CLIENTS[user] = client
    except Exception as e:  
      logger.error(f"[forward {user}] could not start the bot/userbot: {e!r}")
      if resumed:
         return f"<b>Error :</b>\n<code>{e}</code>"   # tried again by run_with_retry
      return await m.edit(e)
    await msg_edit(m, "Processing...")
    try: 
       await client.get_messages(sts.get("FROM"), sts.get("limit"))
    except Exception as e:
       logger.error(f"[forward {user}] cannot read the source chat {sts.get('FROM')}: {e!r}")
       text = f"Source Chat May Be A Private Channel / Group. Use Userbot (User Must Be Member Over There) Or  If Make Your [Bot](t.me/{_bot['username']}) An Admin Over There"
       if resumed:
          await stop(client, user, keep_job=True)
          return text   # tried again by run_with_retry
       await msg_edit(m, text, retry_btn(frwd_id), True)
       return await stop(client, user)
    try:
       k = await client.send_message(i.TO, "Tᴇꜱᴛɪɴɢ......")
       await k.delete()
    except Exception as e:
       logger.error(f"[forward {user}] cannot post in the target chat {i.TO}: {e!r}")
       text = f"Please Make Your [UserBot / Bot](t.me/{_bot['username']}) Admin In Target Channel With Full Permissions"
       if resumed:
          await stop(client, user, keep_job=True)
          return text   # tried again by run_with_retry
       await msg_edit(m, text, retry_btn(frwd_id), True)
       return await stop(client, user)
    temp.forwardings += 1
    await db.add_frwd(user)
    await send(client, user, "♻️ Fᴏʀᴡᴀʀᴅɪɴɢ Rᴇꜱᴜᴍᴇᴅ ᴀꜰᴛᴇʀ ʀᴇꜱᴛᴀʀᴛ" if resumed else "Fᴏʀᴡᴀʀᴅɪɴɢ Sᴛᴀʀᴛᴇᴅ 🗝️")
    if not resumed:
       sts.add(time=True)
    sleep = pick_delay(cfg, _bot['is_bot'])
    await msg_edit(m, "Pʀᴏᴄᴄᴇꜱꜱɪɴɢ...") 
    temp.IS_FRWD_CHAT.append(i.TO)
    temp.lock[user] = locked = True
    temp.ACTIVE[user] = frwd_id
    if locked:
        pool = None
        editor = None
        try:
          MSG = []
          SRC = []
          pling=0
          pacer = Pacer(user, sleep)
          sts.pacer = pacer
          disabled = await db.get_filters(user)
          if TURBO_MODE and not forward_tag and TURBO_CAPTIONS and not TURBO_REMOVE_CAPTION:
             editor = CaptionEditor(client, sts.get('TO'), user)
             editor.start()
             await send(client, user, "⚡ Turbo mode: files are forwarded 100 at a time, their captions are rewritten right after, in the background.")
          elif TURBO_MODE and not forward_tag:
             await send(client, user, "⚡ Turbo mode: files are sent 100 at a time without the 'Forwarded from' tag. " + ("Captions are removed." if TURBO_REMOVE_CAPTION else "Captions stay as in the source."))
          if EXTRA_BOT_TOKENS.strip() and not batch_mode:     # FAST MODE: more bots send together
             extras = await start_extra_bots(user, sts, lambda text: send(client, user, text))
             if extras:
                pool = BotPool(user, client, extras, sleep)
                await send(client, user, f"🚀 Fast mode: {len(extras) + 1} bots are sending together.")
          await save_progress(user, m, sts)
          await edit(m, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', 10, sts)
          print(f"Starting Forwarding Process... From :{sts.get('FROM')} To: {sts.get('TO')} Totel: {sts.get('limit')} Stats : {sts.get('skip')})")
          logger.info(f"[forward {user}] {'resumed' if resumed else 'started'} at message {sts.get('fetched')} of {sts.get('limit')}, delay {sleep}s, break {BREAK_SECONDS}s after every {FILES_BEFORE_BREAK} files")
          async for message in client.iter_messages(
            client,
            chat_id=sts.get('FROM'), 
            limit=int(sts.get('limit')), 
            offset=int(sts.get('fetched') or 0)   # = skip at the start, = saved position after a restart
            ):
                temp.BEAT[user] = time.time()        # sign of life for the stall guard
                if await is_cancelled(client, user, m, sts):
                   return
                await wait_if_paused(user, m, sts)
                if await is_cancelled(client, user, m, sts):
                   return
                if not batch_mode:
                   await save_progress(user, m, sts)   # everything before this message is done
                if temp.SHUTTING_DOWN:
                   return   # bot is stopping: the next start continues from the saved position
                if pling % (100 if batch_mode else 20) == 0: 
                   cfg = await db.get_configs(user)          # settings changed meanwhile (delay, HDTC / PreDVD) apply at once
                   sleep = pick_delay(cfg, _bot['is_bot'])
                   pacer.base = float(sleep)
                   if pool:
                      pool.set_delay(sleep)
                   disabled = await db.get_filters(user)
                   log_progress(user, sts, sleep)
                   await edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', 10, sts)
                pling += 1
                sts.add('fetched')
                if message == "DUPLICATE":
                   sts.add('duplicate')
                   continue 
                elif message == "FILTERED":
                   sts.add('filtered')
                   continue 
                if message.empty or message.service:
                   sts.add('deleted')
                   continue
                if blocked_quality(message, cfg) or settings_filtered(message, cfg, disabled):          # HDTC / PreDVD switched off -> skip this file
                   sts.add('filtered')
                   continue
                if batch_mode:
                   MSG.append(message.id)
                   SRC.append(message)
                   notcompleted = len(MSG)
                   if notcompleted >= 100:          # a full batch (the last, smaller batch is sent after the loop)
                      res = await forward(client, MSG, m, sts, protect, drop_author=not forward_tag)
                      if editor:
                         editor.add(res, SRC, caption)           # caption rewriting runs in the background
                      sts.add('total_files', notcompleted)
                      await count_forwarded(user, notcompleted)
                      await save_progress(user, m, sts)
                      if forward_tag:
                         await asyncio.sleep(max(10, sleep))           # forward-tag mode: as before
                      else:
                         pause = max(TURBO_BATCH_PAUSE, getattr(sts, 'turbo_pause', TURBO_BATCH_PAUSE))
                         await nap(user, pause)
                         sts.turbo_pause = max(TURBO_BATCH_PAUSE, pause - 1)   # calm again -> faster again
                      MSG = []
                      SRC = []
                else:
                   new_caption = custom_caption(message, caption)
                   details = {"msg_id": message.id, "media": media(message), "caption": new_caption, 'button': button, "protect": protect}
                   if pool:
                      sent_ok = await pool.send(details, m, sts)      # several bots, one after another
                   else:
                      sent_ok = await copy(client, details, m, sts)   # False = the file could not be sent (counted as Deleted)
                   if sent_ok:
                      sts.add('total_files')
                      await count_forwarded(user, 1)
                   temp.BEAT[user] = time.time()
                   if not pool:
                      await pacer.wait(lambda secs: edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', secs, sts))
          if batch_mode and MSG:             # the last, smaller batch
             notcompleted = len(MSG)
             res = await forward(client, MSG, m, sts, protect, drop_author=not forward_tag)
             if editor:
                editor.add(res, SRC, caption)
             sts.add('total_files', notcompleted)
             await count_forwarded(user, notcompleted)
             await save_progress(user, m, sts)
             MSG = []
             SRC = []
          if editor:                          # wait until every caption is rewritten
             await editor.drain(lambda text: send(client, user, text))
        except Exception as e:
            if temp.SHUTTING_DOWN:
               return   # bot is restarting: the saved progress continues after the restart
            logger.error(f"[forward {user}] error at message {sts.get('fetched')}: {e!r}", exc_info=True)
            if sts.TO in temp.IS_FRWD_CHAT:
               temp.IS_FRWD_CHAT.remove(sts.TO)
            await stop(client, user, keep_job=True)
            return f'<b>Error :</b>\n<code>{e}</code>'   # tried again by run_with_retry
        finally:
            await close_pool(pool)      # stop the extra bots
            if editor:
                await editor.close()    # stop the caption editor
        temp.IS_FRWD_CHAT.remove(sts.TO)
        logger.info(f"[forward {user}] completed: sent {sts.get('total_files')}, filtered {sts.get('filtered')}, failed/deleted {sts.get('deleted')}")
        await send(client, user, "Fᴏʀᴡᴀʀᴅɪɴɢ Cᴏᴍᴩʟᴇᴛᴇᴅ 😇")
        await edit(m, 'Completed', "completed", sts) 
        await stop(client, user)
            
async def send_file(bot, msg, sts, same_bot=True):
   """Sends one message to the target chat. FloodWait / other errors are raised, the caller handles them.
   same_bot=False: a file_id of another bot is useless here, so the bot copies the message itself."""
   if same_bot and msg.get("media") and msg.get("caption"):
      await bot.send_cached_media(
            chat_id=sts.get('TO'),
            file_id=msg.get("media"),
            caption=msg.get("caption"),
            parse_mode=enums.ParseMode.HTML,
            reply_markup=msg.get('button'),
            protect_content=msg.get("protect"))
   else:
      await bot.copy_message(
            chat_id=sts.get('TO'),
            from_chat_id=sts.get('FROM'),
            caption=msg.get("caption"),
            message_id=msg.get("msg_id"),
            parse_mode=enums.ParseMode.HTML,
            reply_markup=msg.get('button'),
            protect_content=msg.get("protect"))

async def copy(bot, msg, m, sts):
   try:                                  
     await send_file(bot, msg, sts)
     return True
   except FloodWait as e:
     pacer = getattr(sts, 'pacer', None)
     logger.info(f"[forward {_uid(sts)}] Telegram FloodWait: must wait {e.value}s (after {getattr(pacer, 'count', '?')} files in this round, the bot's own break is after {FILES_BEFORE_BREAK})")
     if pacer:
        pacer.flood(e.value)       # new round of files starts after the wait
     temp.BEAT[_uid(sts)] = time.time() + e.value + 60     # waiting for Telegram is not a stall
     await edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', e.value, sts)
     await asyncio.sleep(e.value + 1)
     await edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', 10, sts)
     return await copy(bot, msg, m, sts)
   except Exception as e:
     if temp.SHUTTING_DOWN:
        raise   # bot is restarting: don't count this message as lost, it is redone after the restart
     logger.error(f"[forward {_uid(sts)}] could not send message {msg.get('msg_id')} to {sts.get('TO')}: {type(e).__name__}: {e}")
     sts.add('deleted')
     return False
        
async def forward(bot, msg, m, sts, protect, drop_author=False):
   try:
     extra = {}
     if drop_author:                      # turbo: no "Forwarded from" tag
        extra['drop_author'] = True
        if TURBO_REMOVE_CAPTION:
           extra['remove_caption'] = True
     return await bot.forward_messages(
           chat_id=sts.get('TO'),
           from_chat_id=sts.get('FROM'), 
           protect_content=protect,
           message_ids=msg,
           **extra)
   except FloodWait as e:
     logger.info(f"[forward {_uid(sts)}] Telegram FloodWait: must wait {e.value}s (batch mode)")
     temp.BEAT[_uid(sts)] = time.time() + e.value + 60     # waiting for Telegram is not a stall
     sts.turbo_pause = min(max(getattr(sts, 'turbo_pause', TURBO_BATCH_PAUSE), TURBO_BATCH_PAUSE) * 2, TURBO_MAX_PAUSE)
     await edit(m, 'Progressing', e.value, sts)
     await asyncio.sleep(e.value + 1)
     await edit(m, 'Progressing', 10, sts)
     return await forward(bot, msg, m, sts, protect, drop_author)

PROGRESS = """
📈 Pᴇʀᴄᴇɴᴛᴀɢᴇ : {0} %
♻️ Fᴇᴛᴄʜᴇᴅ : {1}
🔥 Fᴏʀᴡᴀʀᴅᴇᴅ : {2}
🫠 Rᴇᴍᴀɪɴɪɴɢ : {3}
📊 Sᴛᴀᴛᴜꜱ : {4}
⏳️ Eᴛᴀ : {5}
"""

async def msg_edit(msg, text, button=None, wait=None):
    try:
        return await msg.edit(text, reply_markup=button)
    except MessageNotModified:
        pass 
    except FloodWait as e:
        if wait:
           await asyncio.sleep(e.value)
           return await msg_edit(msg, text, button, wait)
        
def _uid(sts):
   try:
      return int(str(sts.id).split('-')[0])
   except Exception:
      return 0

def build_status(sts, status):
   """The status text and its numbers (used by the status message and by /status)."""
   i = sts.get(full=True)
   status = 'Fᴏʀᴡᴀʀᴅɪɴɢ' if status == 10 else f"Sʟᴇᴇᴩɪɴɢ {status} s" if str(status).isnumeric() else status
   total = float(i.total) or 1.0
   percentage = "{:.0f}".format(min(float(i.fetched) * 100 / total, 100))
   diff = max(int(time.time() - i.start), 1) if i.start else 1
   speed = max(i.fetched - i.skip, 0) / diff                      # messages per second
   remaining_ms = round((i.total - i.fetched) / speed * 1000) if speed > 0 and i.total > i.fetched else 0
   elapsed_ms = diff * 1000
   estimated_total_time = elapsed_ms + remaining_ms
   progress = "▰{0}{1}".format(
       ''.join(["▰" for _ in range(math.floor(int(percentage) / 10))]),
       ''.join(["▱" for _ in range(10 - math.floor(int(percentage) / 10))]))
   if status in ["cancelled", "completed"]:
      last = f"⏱ <b>Tɪᴍᴇ :</b> <code>{TimeFormatter(milliseconds=elapsed_ms) or '0 s'}</code>"
   else:
      last = f"⏰ <b>Eᴛᴀ :</b> <code>{TimeFormatter(milliseconds=remaining_ms) or '0 s'}</code>"
   text = TEXT.format(i.fetched, i.total_files, i.duplicate, i.deleted, i.skip, i.filtered, status, percentage,
                      f"{progress}\n\n{last}")
   return text, status, estimated_total_time, percentage, i

def control_row(user):
   """Pause / Resume and Cancel buttons of a running forward."""
   paused = temp.PAUSE.get(user)
   return [InlineKeyboardButton('▶️ Rᴇꜱᴜᴍᴇ' if paused else '⏸ Pᴀᴜꜱᴇ', 'resume_frwd' if paused else 'pause_frwd'),
           InlineKeyboardButton('✖️ Cᴀɴᴄᴇʟ ✖️', 'terminate_frwd')]

async def edit(msg, title, status, sts):
   text, status, estimated_total_time, percentage, i = build_status(sts, status)
   button = [[InlineKeyboardButton(title, f'fwrdstatus#{status}#{estimated_total_time}#{percentage}#{i.id}')]]
   if status in ["cancelled", "completed"]:
      button.append(
         [InlineKeyboardButton('◈ Uᴩᴅᴀᴛᴇ ◈', url='https://t.me/trendi_Backup'),
         InlineKeyboardButton('⦿ Sᴜᴩᴩᴏʀᴛ ⦿', url='https://t.me/Goflix_Disscussion')]
         )
   else:
      button.append(control_row(_uid(sts)))
   await msg_edit(msg, text, InlineKeyboardMarkup(button))

def pause_state(user):
   return 'Pᴀᴜꜱᴇᴅ ⏸' if temp.PAUSE.get(user) else 10

def running_sts(user):
   """The STS of the forward that is running for this user, or None."""
   frwd_id = temp.ACTIVE.get(user)
   sts = STS(frwd_id) if frwd_id else None
   return sts if (sts and sts.verify() and temp.lock.get(user)) else None

async def wait_if_paused(user, m, sts):
   """Hold here while the user has paused the forward (Cancel still works)."""
   if not temp.PAUSE.get(user):
      return
   await save_progress(user, m, sts)
   await edit(m, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', pause_state(user), sts)
   while temp.PAUSE.get(user) and not temp.CANCEL.get(user) and not temp.SHUTTING_DOWN:
      temp.BEAT[user] = time.time()
      await asyncio.sleep(2)
   if not temp.CANCEL.get(user) and not temp.SHUTTING_DOWN:
      await edit(m, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', 10, sts)

@Client.on_callback_query(filters.regex(r'^(pause|resume)_frwd$'))
async def pause_resume(bot, q):
   user = q.from_user.id
   sts = running_sts(user)
   if not sts:
      return await q.answer("No forward is running now.", show_alert=True)
   pausing = q.data.startswith('pause')
   temp.PAUSE[user] = pausing
   try:
      await db.set_fwd_paused(user, pausing)
   except Exception as e:
      logger.error(f"Could not save pause state: {e}")
   await q.answer("⏸ Paused. Press Resume to continue." if pausing else "▶️ Resumed")
   await edit(q.message, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', pause_state(user), sts)

@Client.on_message(filters.private & filters.command(['status']))
async def my_status(bot, message):
   """Shows the running forward of this user, even if the old status message is lost."""
   user = message.from_user.id
   sts = running_sts(user)
   if sts:
      text = build_status(sts, pause_state(user))[0]
      markup = InlineKeyboardMarkup([[InlineKeyboardButton('🔄 Rᴇꜰʀᴇꜱʜ', 'refresh_frwd')], control_row(user)])
      return await message.reply_text(text, reply_markup=markup, quote=True)
   if await db.get_fwd_job(user):
      return await message.reply_text("♻️ Your forward is saved and is starting again. Send /status again in a moment.", quote=True)
   autos = await db.auto.count_documents({'user_id': user})
   extra = f"\n\n🔁 Auto forwards running : {autos} (see /autolist)" if autos else ""
   await message.reply_text("No forward is running now. Start one with /forward." + extra, quote=True)

@Client.on_callback_query(filters.regex(r'^refresh_frwd$'))
async def refresh_status(bot, q):
   user = q.from_user.id
   sts = running_sts(user)
   if not sts:
      return await q.answer("No forward is running now.", show_alert=True)
   text = build_status(sts, pause_state(user))[0]
   markup = InlineKeyboardMarkup([[InlineKeyboardButton('🔄 Rᴇꜰʀᴇꜱʜ', 'refresh_frwd')], control_row(user)])
   await msg_edit(q.message, text, markup)
   await q.answer("Updated")

# ---------------- HDTC / PreDVD files and the delay between files
_QUALITY = {
   'hdtc': re.compile(r'(?<![a-z0-9])hd ?tc(?![a-z0-9])'),
   'predvd': re.compile(r'(?<![a-z0-9])pre ?dvd(?: ?rip)?(?![a-z0-9])'),
}

def blocked_quality(msg, cfg):
   """True if this file is HDTC / PreDVD and the user switched that type OFF in /settings -> skip the file."""
   off = [k for k in _QUALITY if cfg.get(k, True) is False]
   if not off or not getattr(msg, 'media', None):
      return False
   obj = getattr(msg, msg.media.value, None)
   text = ' '.join(x for x in (getattr(obj, 'file_name', None), str(msg.caption) if msg.caption else None) if x)
   text = re.sub(r'[\W_]+', ' ', text.lower())
   return any(_QUALITY[k].search(text) for k in off)

def pick_delay(cfg, is_bot):
   """Seconds to wait between two files: the user's setting, or the default (1 s bot / 10 s userbot)."""
   try:
      d = int(cfg.get('delay') or 0)
   except (TypeError, ValueError):
      d = 0
   return d if d > 0 else (1 if is_bot else 10)

# ---------------- speed control: files in rounds, a break after every round, slows down by itself on FloodWait
TURBO_MODE = os.environ.get("TURBO_MODE", "1").strip().lower() not in ("0", "false", "no", "off")
# TURBO_MODE (ON by default; TURBO_MODE=0 in Koyeb switches it off): ONE bot sends up to 100 files in a single request
# (no "Forwarded from" tag). Much faster, but the captions can NOT be rewritten: they stay as in the source,
# unless TURBO_REMOVE_CAPTION is on (then no caption at all).
TURBO_BATCH_PAUSE = 3.0   # seconds between two batches of 100 files
TURBO_MAX_PAUSE = 30.0    # after a FloodWait the pause doubles up to this value and then shrinks again, batch by batch
TURBO_REMOVE_CAPTION = os.environ.get("TURBO_REMOVE_CAPTION", "").strip().lower() in ("1", "true", "yes", "on")
FILES_BEFORE_BREAK = 30   # send this many files, then take a break
BREAK_SECONDS = 30        # length of that break
ADAPTIVE_SLOWDOWN = False # True = every FloodWait also makes the delay / break longer (safer but slower). False = fixed speed
MAX_EXTRA_DELAY = 5.0     # (only if ADAPTIVE_SLOWDOWN) most seconds that can be added between two files
MAX_BREAK_SECONDS = 120
_PACE = {}                # what was learned per user (kept until the bot restarts)

async def nap(user, seconds, watch=True):
   """Sleep, but wake up at once if the forward is cancelled / the bot stops."""
   end = time.monotonic() + seconds
   while True:
      left = end - time.monotonic()
      if left <= 0 or (watch and (temp.CANCEL.get(user) or temp.SHUTTING_DOWN)):
         return
      if watch:
         temp.BEAT[user] = time.time()
      await asyncio.sleep(min(1, left))

class Pacer:
   """Keeps the forward speed just under Telegram's flood limit.
   - every file waits the user's delay from /settings (default 1 s)
   - after FILES_BEFORE_BREAK files there is a break of BREAK_SECONDS
   - if Telegram sends a FloodWait the bot waits it out and a new round of files starts
   - only with ADAPTIVE_SLOWDOWN = True: FloodWaits also make delay and break longer (3 calm rounds make them shorter)."""
   def __init__(self, user, base, watch=True):
      self.user, self.base, self.watch = user, float(base), watch
      learned = _PACE.get(user, {}) if ADAPTIVE_SLOWDOWN else {}
      self.extra = learned.get('extra', 0.0)
      self.rest = learned.get('rest', BREAK_SECONDS)
      self.count = 0
      self.calm = 0
      self._mark = None      # when the last file's wait ended

   @property
   def delay(self):
      return self.base + self.extra

   def _save(self):
      _PACE[self.user] = {'extra': self.extra, 'rest': self.rest}

   def flood(self, seconds=0):
      self.count = 0          # Telegram already made us wait -> a new round of files starts
      self._mark = None
      self.calm = 0
      if not ADAPTIVE_SLOWDOWN:
         return
      self.extra = min(self.extra + 0.5, MAX_EXTRA_DELAY)
      self.rest = min(self.rest + 10, MAX_BREAK_SECONDS)
      self._save()

   async def wait(self, on_break=None):
      """Call after every file that was sent."""
      self.count += 1
      if self.count < FILES_BEFORE_BREAK:
         spent = (_now() - self._mark) if self._mark is not None else 0.0   # time already used by sending / saving this file
         await nap(self.user, max(0.0, self.delay - spent), self.watch)
         self._mark = _now()
         return
      self.count = 0
      self.calm += 1
      if ADAPTIVE_SLOWDOWN and self.calm >= 3 and (self.extra > 0 or self.rest > BREAK_SECONDS):
         self.extra = max(0.0, self.extra - 0.25)
         self.rest = max(BREAK_SECONDS, self.rest - 5)
         self.calm = 0
         self._save()
      logger.info(f"[pace {self.user}] planned break {int(self.rest)}s after {FILES_BEFORE_BREAK} files")
      if on_break:
         try: await on_break(int(self.rest))
         except Exception: pass
      await nap(self.user, self.rest, self.watch)
      self._mark = _now()
      if on_break:
         try: await on_break(10)
         except Exception: pass

# ---------------- /settings filters (message types, extension, keywords, size)
def settings_filtered(msg, cfg, disabled):
   """True if the user's /settings say this message must NOT be forwarded."""
   for kind in disabled:                                  # message type switched OFF (photo, audio, ...)
      if getattr(msg, kind, None):
         return True
   obj = getattr(msg, msg.media.value, None) if getattr(msg, 'media', None) else None
   name = (getattr(obj, 'file_name', None) or '').lower()
   exts = [e.strip().lower().lstrip('.') for e in (cfg.get('extension') or []) if e and e.strip()]
   if exts and name and any(name.endswith('.' + e) for e in exts):      # extension not wanted
      return True
   words = [k.strip().lower() for k in (cfg.get('keywords') or []) if k and k.strip()]
   if words:                                              # only files with one of these words
      hay = f"{name} {msg.caption or ''} {msg.text or ''}".lower()
      if not any(w in hay for w in words):
         return True
   limit_mb = cfg.get('file_size') or 0
   size = getattr(obj, 'file_size', None)
   if limit_mb and size:
      mb = size / (1024 * 1024)
      if cfg.get('size_limit') is True and mb <= limit_mb:    # "more than X MB" are forwarded
         return True
      if cfg.get('size_limit') is False and mb >= limit_mb:   # "less than X MB" are forwarded
         return True
   return False

# ---------------- FAST MODE: several bots send one after another (order stays the same)
EXTRA_BOT_TOKENS = os.environ.get("EXTRA_BOT_TOKENS", "")   # more bot tokens (space or comma between them); every bot must be admin in the target channel
POOL_BOT_DELAY = 3.0      # seconds between two files of the SAME bot (about 20 files a minute per bot, under Telegram's flood limit)

def _now():
   return time.monotonic()

class Worker:
   def __init__(self, name, client, is_main):
      self.name, self.client, self.is_main = name, client, is_main
      self.ready_at = 0.0

class BotPool:
   """The main bot and the extra bots send the files one after another, in the original order.
   Every bot waits POOL_BOT_DELAY seconds between its own files (so it never reaches Telegram's flood limit)
   and the next bot sends meanwhile: speed = number of bots x one bot.
   A bot that still gets a FloodWait rests for that time, the other bots go on."""
   def __init__(self, user, main, extras, delay):
      self.user = user
      self.delay = max(float(delay), POOL_BOT_DELAY)
      self.workers = [Worker('main bot', main, True)] + [Worker(f'extra bot {n}', c, False) for n, c in enumerate(extras, 1)]

   def set_delay(self, delay):
      self.delay = max(float(delay), POOL_BOT_DELAY)

   async def send(self, msg, m, sts):
      """Send one file with the bot that is ready first. Returns True / False like copy()."""
      while True:
         w = min(self.workers, key=lambda x: x.ready_at)
         await nap(self.user, w.ready_at - _now())
         if temp.SHUTTING_DOWN:
            raise RuntimeError("bot is restarting")
         if temp.CANCEL.get(self.user):
            return False
         try:
            await send_file(w.client, msg, sts, same_bot=w.is_main)
            w.ready_at = _now() + self.delay
            return True
         except FloodWait as e:
            logger.info(f"[forward {self.user}] FloodWait {e.value}s for the {w.name}: it rests, the other bots go on")
            w.ready_at = _now() + e.value + 1
            temp.BEAT[self.user] = time.time() + e.value + 60
         except Exception as e:
            if temp.SHUTTING_DOWN:
               raise
            if not w.is_main and len(self.workers) > 1:      # a broken extra bot is dropped, the file is sent by another bot
               logger.error(f"[forward {self.user}] {w.name} failed ({type(e).__name__}: {e}) and is not used any more")
               self.workers.remove(w)
               try: await w.client.stop()
               except Exception: pass
               continue
            logger.error(f"[forward {self.user}] could not send message {msg.get('msg_id')} to {sts.get('TO')}: {type(e).__name__}: {e}")
            sts.add('deleted')
            return False

async def start_extra_bots(user, sts, notify):
   """Starts the bots from EXTRA_BOT_TOKENS. A bot that cannot read the source or is not an admin in the target is skipped."""
   ready = []
   for n, token in enumerate([t for t in re.split(r'[\s,]+', EXTRA_BOT_TOKENS) if t], 1):
      c, who = None, f"Extra bot {n}"
      try:
         c = CLIENT.client({'is_bot': True, 'token': token})
         await c.start()
         me = await c.get_me()
         who = f"Extra bot {n} (@{me.username})" if getattr(me, 'username', None) else who
         await c.get_messages(sts.get('FROM'), sts.get('limit'))
         member = await c.get_chat_member(sts.get('TO'), "me")
         is_admin = member.status in (enums.ChatMemberStatus.ADMINISTRATOR, enums.ChatMemberStatus.OWNER)
         if not is_admin or getattr(getattr(member, 'privileges', None), 'can_post_messages', True) is False:
            raise RuntimeError("it is not an admin (with permission to post) in the target channel")
         ready.append(c)
      except Exception as e:
         logger.error(f"[forward {user}] {who} skipped: {type(e).__name__}: {e}")
         try: await notify(f"⚠️ {who} is not used: {e}")
         except Exception: pass
         if c:
            try: await c.stop()
            except Exception: pass
   return ready

async def close_pool(pool):
   if not pool:
      return
   for w in pool.workers:
      if not w.is_main:
         try: await w.client.stop()
         except Exception: pass

# ---------------- TURBO + CAPTIONS: forward 100 files at once, then rewrite their captions in the background
TURBO_CAPTIONS = os.environ.get("TURBO_CAPTIONS", "1").strip().lower() not in ("0", "false", "no", "off")
# TURBO_CAPTIONS (ON by default; TURBO_CAPTIONS=0 keeps the original captions = fastest): turbo cannot change captions while
# forwarding, so the captions are rewritten right afterwards (links/tags removed, file name, duration, language, size ...)
EDIT_DELAY = 0.5          # seconds between two caption edits (grows after a FloodWait, shrinks again)
EDIT_MAX_DELAY = 8.0

def same_file(new, src):
   """True if the forwarded copy really is the copy of this source message (so a caption never lands on the wrong file)."""
   kind = getattr(src, 'media', None)
   if not kind or getattr(new, 'media', None) != kind:
      return False
   a, b = getattr(new, kind.value, None), getattr(src, kind.value, None)
   sa, sb = getattr(a, 'file_size', None), getattr(b, 'file_size', None)
   return sa == sb if (sa is not None and sb is not None) else True

class CaptionEditor:
   """Rewrites the captions of forwarded files one after another, in the background, while the next batches go out."""
   def __init__(self, client, to_chat, user, watch=True):
      self.client, self.to, self.user, self.watch = client, to_chat, user, watch
      self.queue = asyncio.Queue()
      self.delay = EDIT_DELAY
      self.done = self.failed = self.skipped = 0
      self.streak = 0
      self.busy = False
      self.task = None

   def start(self):
      self.task = asyncio.create_task(self._run())

   def pending(self):
      return self.queue.qsize() + (1 if self.busy else 0)

   def add(self, new_msgs, src_msgs, template):
      """Pairs every forwarded copy with its source message and queues the new caption. Returns how many were queued."""
      if new_msgs is None:
         new_msgs = []
      elif not isinstance(new_msgs, list):
         new_msgs = [new_msgs]
      if len(new_msgs) != len(src_msgs):
         logger.warning(f"[forward {self.user}] Telegram returned {len(new_msgs)} messages for {len(src_msgs)} files: captions of this batch are left as they are")
         self.skipped += len(src_msgs)
         return 0
      queued = 0
      for new, src in zip(new_msgs, src_msgs):
         if not new or getattr(new, 'empty', False) or not same_file(new, src):
            self.skipped += 1
            continue
         cap = custom_caption(src, template)
         if cap is None:
            continue
         self.queue.put_nowait((new.id, cap))
         queued += 1
      return queued

   async def _edit(self, msg_id, cap):
      while True:
         try:
            await self.client.edit_message_caption(chat_id=self.to, message_id=msg_id, caption=cap, parse_mode=enums.ParseMode.HTML)
            self.done += 1
            self.streak += 1
            if self.streak >= 20:                       # 20 edits without a FloodWait -> a little faster again
               self.streak = 0
               self.delay = max(EDIT_DELAY, self.delay * 0.85)
            return
         except MessageNotModified:
            self.done += 1
            return
         except FloodWait as e:
            logger.info(f"[forward {self.user}] Telegram FloodWait: must wait {e.value}s (caption edit)")
            temp.BEAT[self.user] = time.time() + e.value + 60
            self.delay = min(max(self.delay * 2, 1.0), EDIT_MAX_DELAY)
            self.streak = 0
            await asyncio.sleep(e.value + 1)

   async def _run(self):
      while True:
         item = await self.queue.get()
         if item is None:
            return
         self.busy = True
         try:
            await self._edit(*item)
         except asyncio.CancelledError:
            raise
         except Exception as e:
            self.failed += 1
            logger.error(f"[forward {self.user}] caption of message {item[0]} could not be changed: {type(e).__name__}: {e}")
         finally:
            self.busy = False
         await nap(self.user, self.delay, self.watch)

   async def drain(self, notify=None):
      """Wait until every queued caption is rewritten (stops at once when the forward is cancelled)."""
      total = self.pending()
      if notify and total > 5:
         try: await notify(f"✏️ Forwarding done. Now rewriting the captions of {total} files...")
         except Exception: pass
      while self.pending() > 0:
         if (self.watch and temp.CANCEL.get(self.user)) or temp.SHUTTING_DOWN:
            return
         if self.task and self.task.done():
            return
         temp.BEAT[self.user] = time.time()
         await asyncio.sleep(1)
      logger.info(f"[forward {self.user}] captions rewritten: {self.done}, failed: {self.failed}, left unchanged: {self.skipped}")

   async def close(self):
      if self.task and not self.task.done():
         self.task.cancel()
         try: await self.task
         except BaseException: pass

async def is_cancelled(client, user, msg, sts):
   if temp.CANCEL.get(user)==True:
      logger.info(f"[forward {user}] cancelled by the user at message {sts.get('fetched')}, sent {sts.get('total_files')}")
      temp.IS_FRWD_CHAT.remove(sts.TO)
      await edit(msg, "Cancelled", "completed", sts)
      await send(client, user, "❌ Forwarding Process Cancelled")
      await stop(client, user)
      return True 
   return False 

async def stop(client, user, keep_job=False):
   try:
     await client.stop()
   except Exception as e:
     logger.debug(f"[forward {user}] could not stop the client: {e!r}")
   await db.rmve_frwd(user)
   temp.CLIENTS.pop(user, None)
   if not keep_job:
      await db.del_fwd_job(user)  # finished / cancelled -> nothing to continue
      temp.PAUSE.pop(user, None)
      temp.ACTIVE.pop(user, None)
   temp.forwardings -= 1
   temp.lock[user] = False 
    
async def send(bot, user, text):
   try:
      await bot.send_message(user, text=text)
   except:
      pass 
     
# ------------------------------------------------------------ keep progress / continue after restart
async def save_progress(user, m, sts):
   """Save where the forward is, so it can continue after a bot restart."""
   if temp.CANCEL.get(user):
      return
   try:
      snap = dict(sts.data[sts.id])
      start = snap.pop('start', 0)
      await db.save_fwd_job(user, {
         'frwd_id': sts.id,
         'chat_id': m.chat.id if m else user,
         'msg_id': m.id if m else 0,
         'elapsed': (time.time() - start) if start else 0,
         'paused': bool(temp.PAUSE.get(user)),
         'sts': snap})
   except Exception as e:
      logger.error(f"Could not save forward progress: {e}")


class BotApiMessage:
   """The status message, edited with plain web requests (Bot API).
   A fresh server (for example a Koyeb restart) has no saved Telegram session, so the bot does not
   know the user yet and Pyrogram cannot edit or send to them until they write again.
   The Bot API has no such limit, so the forward can continue by itself."""
   def __init__(self, chat_id, msg_id):
      self.chat = _types.SimpleNamespace(id=chat_id)
      self.id = msg_id

   @staticmethod
   async def _call(method, payload):
      url = f"https://api.telegram.org/bot{Config.BOT_TOKEN}/{method}"
      async with aiohttp.ClientSession() as session:
         async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=30)) as r:
            return await r.json()

   @staticmethod
   def _markup(reply_markup):
      if not reply_markup:
         return None
      rows = []
      for row in reply_markup.inline_keyboard:
         out = []
         for b in row:
            d = {'text': b.text}
            if b.url:
               d['url'] = b.url
            elif b.callback_data is not None:
               cd = b.callback_data
               d['callback_data'] = cd.decode() if isinstance(cd, bytes) else cd
            out.append(d)
         rows.append(out)
      return {'inline_keyboard': rows}

   @staticmethod
   def _to_html(text):
      def link(m):
         url = m.group(2)
         if not re.match(r'^(https?|tg)://', url):
            url = 'https://' + url
         return f'<a href="{url}">{m.group(1)}</a>'
      return re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', link, str(text))

   @classmethod
   async def send(cls, chat_id, text):
      try:
         r = await cls._call('sendMessage', {'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML'})
         if r.get('ok'):
            return cls(chat_id, r['result']['message_id'])
      except Exception as e:
         logger.error(f"Could not send status message: {e}")
      return cls(chat_id, 0)

   async def edit(self, text, reply_markup=None):
      if not self.id:
         return None
      payload = {'chat_id': self.chat.id, 'message_id': self.id, 'text': self._to_html(text),
                 'parse_mode': 'HTML', 'disable_web_page_preview': True}
      markup = self._markup(reply_markup)
      if markup:
         payload['reply_markup'] = markup
      try:
         r = await self._call('editMessageText', payload)
         if not r.get('ok') and 'parse entities' in str(r.get('description', '')).lower():
            payload.pop('parse_mode')
            payload['text'] = re.sub(r'<[^>]+>', '', payload['text'])
            r = await self._call('editMessageText', payload)
      except Exception as e:
         logger.error(f"Status message edit failed: {e}")
         return None
      if r.get('ok'):
         return self
      desc = str(r.get('description', ''))
      if 'not modified' in desc:
         raise MessageNotModified()
      if r.get('error_code') == 429:
         raise FloodWait(value=int((r.get('parameters') or {}).get('retry_after', 5)))
      logger.error(f"Status message edit failed: {desc}")   # a deleted status message must not stop the forward
      return None


CANCEL_MARKUP = InlineKeyboardMarkup([[InlineKeyboardButton('✖️ Cᴀɴᴄᴇʟ ✖️', 'terminate_frwd')]])


_LAST_LOG = {}
_CAPTION_WARNED = set()

def log_progress(user, sts, delay):
   """One line in the log about the running forward (at most one per minute)."""
   if time.time() - _LAST_LOG.get(user, 0) < 60:
      return
   _LAST_LOG[user] = time.time()
   total = float(sts.get('total') or 1)
   logger.info(f"[forward {user}] {min(float(sts.get('fetched')) * 100 / total, 100):.1f}% | message {sts.get('fetched')} of {sts.get('limit')} | "
               f"sent {sts.get('total_files')} | filtered {sts.get('filtered')} | failed/deleted {sts.get('deleted')} | delay {delay}s")

STALL_SECONDS = 300   # a forward that shows no sign of life for this long is stopped and started again from its saved position

async def count_forwarded(user, count):
   """Add to the number of files this user has forwarded (shown to the owner in /stats)."""
   try:
      await db.add_forwarded(user, count)
   except Exception as e:
      logger.error(f"Could not count forwarded files: {e}")

async def run_guarded(user, frwd_id, m, resumed=False):
   """run_forward + a stall guard: if the forward hangs (network stuck, nothing happens) it is cancelled
   and handed back to run_with_retry, which starts it again from the saved position."""
   temp.BEAT[user] = time.time()
   task = asyncio.create_task(run_forward(user, frwd_id, m, resumed=resumed))
   try:
      while True:
         done, _ = await asyncio.wait({task}, timeout=min(30, STALL_SECONDS))
         if done:
            return task.result()
         idle = time.time() - temp.BEAT.get(user, time.time())
         if idle > STALL_SECONDS and not temp.PAUSE.get(user) and not temp.SHUTTING_DOWN:
            logger.error(f"Forward of user {user} made no progress for {int(idle)} s - starting it again")
            task.cancel()
            await asyncio.wait({task}, timeout=15)
            to = STS(frwd_id).get('TO') if STS(frwd_id).verify() else None
            try:
               await asyncio.wait_for(stop(temp.CLIENTS.get(user), user, keep_job=True), 30)
            except Exception:
               pass
            temp.lock[user] = False
            if to in temp.IS_FRWD_CHAT:
               temp.IS_FRWD_CHAT.remove(to)
            return f"⚠️ The forward was stuck for {int(idle // 60)} minutes (no answer from Telegram)."
   except asyncio.CancelledError:
      task.cancel()
      raise


async def run_with_retry(user, frwd_id, m, resumed=False):
   """Runs the forward. If something goes wrong the forward is NOT dropped: it is tried again
   after a short wait (the Cancel button stops it for good)."""
   delay = 30
   for attempt in range(12):
      res = await run_guarded(user, frwd_id, m, resumed=resumed)
      if not isinstance(res, str):
         return
      if temp.SHUTTING_DOWN or temp.CANCEL.get(user) or not await db.get_fwd_job(user):
         return
      logger.warning(f"Forward of user {user} failed, trying again in {delay}s: {res}")
      await msg_edit(m, f"{res}\n\n♻️ Trying again in {delay} seconds. Press Cancel to stop.", CANCEL_MARKUP, True)
      for _ in range(delay):
         await asyncio.sleep(1)
         if temp.CANCEL.get(user) or temp.SHUTTING_DOWN:
            break
      if temp.CANCEL.get(user) or temp.SHUTTING_DOWN:
         return
      job = await db.get_fwd_job(user)
      if not job:
         return
      STS(frwd_id).restore(job)   # go back to the last saved position
      delay = min(delay * 2, 300)
      resumed = True
   await msg_edit(m, f"{res}\n\nCould not continue. It will try again after the next restart.", None, True)


async def _resume_one(bot, job):
   user, frwd_id = job['user_id'], job['frwd_id']
   try:
      if temp.CANCEL.get(user) or not await db.get_fwd_job(user):
         return   # the user stopped it in the meantime
      if job.get('chat_id') and job.get('msg_id'):
         m = BotApiMessage(job['chat_id'], job['msg_id'])
      else:
         m = await BotApiMessage.send(user, "♻️ Rᴇꜱᴜᴍɪɴɢ ʏᴏᴜʀ ꜰᴏʀᴡᴀʀᴅ...")
      STS(frwd_id).restore(job)
      temp.PAUSE[user] = bool(job.get('paused'))
      await run_with_retry(user, frwd_id, m, resumed=True)
   except Exception as e:
      logger.error(f"Could not resume forward of {user}: {e}")


async def resume_forwards(bot):
   """After a restart: continue every forward that was still running. Only Cancel / finishing removes a forward."""
   await asyncio.sleep(20)
   try:
      jobs = await db.get_fwd_jobs()
   except Exception as e:
      logger.error(f"Could not read saved forwards: {e}")
      return
   for job in jobs:
      logger.info(f"Resuming forward of user {job.get('user_id')} from message {job.get('sts', {}).get('fetched')}")
      asyncio.create_task(_resume_one(bot, job))
      await asyncio.sleep(3)


# ------------------------------------------------------------ caption builder
CAPTION_BRAND = "Goflix files"   # extra line in the default caption ("" removes it)
DEFAULT_LANG = os.environ.get("DEFAULT_LANG", "")   # used when the file name has no language, e.g. "English" ("" = no Lang line)
IGNORE_OLD_SAVED_CAPTION = True  # a caption saved in /settings is used only if it contains {duration} or {lang}

LANGUAGES = ["tamil", "telugu", "hindi", "malayalam", "kannada", "english", "bengali", "marathi",
             "punjabi", "gujarati", "bhojpuri", "urdu", "odia", "korean", "japanese", "chinese",
             "spanish", "french", "german", "russian", "arabic", "thai", "turkish", "indonesian"]
LANG_SHORT = {"tam": "Tamil", "tel": "Telugu", "hin": "Hindi", "mal": "Malayalam", "kan": "Kannada", "eng": "English"}

_ANCHOR = re.compile(r'<a\s[^>]*>.*?</a>', re.I | re.S)
_URL = re.compile(r'(?:https?://|www\.|t\.me/|telegram\.me/|telegram\.dog/)[^\s<]+', re.I)
_MENTION = re.compile(r'(?<![\w.])@\w{3,}')
_BRACKET_WITH_LINK = re.compile(r'[\[\(\{][^\]\)\}]*(?:@\w|https?://|www\.|t\.me/)[^\]\)\}]*[\]\)\}]', re.I)
_EMPTY_BRACKETS = re.compile(r'[\[\(\{]\s*[\]\)\}]')


def clean_text(text):
  """Remove links, @tags and the text-links of a caption. Empty / dangling leftover lines are dropped."""
  if not text:
    return ''
  text = _ANCHOR.sub('\x00', text)          # \x00 marks "a link was here"
  out = []
  for line in text.splitlines():
    cut = '\x00' in line
    new = line.replace('\x00', '')
    for rx in (_BRACKET_WITH_LINK, _URL, _MENTION):
      new, n = rx.subn('', new)
      cut = cut or bool(n)
    new = _EMPTY_BRACKETS.sub('', new)
    new = re.sub(r'[ \t]{2,}', ' ', new).strip()
    if cut and re.search(r'[:\-|>»]\s*$', new):   # e.g. "Join :" left after the link was removed
      continue
    if not new:
      if not line.strip() and out and out[-1]:
        out.append('')
    elif not re.fullmatch(r'[\W_]+', new):          # skip lines left with only symbols
      out.append(new)
  return '\n'.join(out).strip()


def clean_filename(name):
  """Remove channel tags / links from a file name (extension is kept)."""
  if not name:
    return ''
  root, ext = os.path.splitext(name)
  cleaned = _BRACKET_WITH_LINK.sub('', root)
  cleaned = re.sub(r'(?:https?://|www\.)\S+', '', cleaned, flags=re.I)
  cleaned = re.sub(r'@[A-Za-z0-9]+', '', cleaned)
  if cleaned == root:                        # nothing to remove -> keep the name exactly as it is
    return name
  cleaned = re.sub(r'^[\s._\-]+|[\s._\-]+$', '', cleaned)
  return (cleaned + ext) if cleaned else name


def detect_lang(text):
  """Languages named in the file name, e.g. 'Tamil' or 'Tamil, Hindi'."""
  tokens = [t for t in re.split(r'[^a-z]+', (text or '').lower()) if t]
  found = []
  for i, tok in enumerate(tokens):
    nxt = tokens[i + 1] if i + 1 < len(tokens) else ''
    name = tok.title() if tok in LANGUAGES else LANG_SHORT.get(tok)
    if name and not nxt.startswith(('sub', 'esub')) and name not in found:
      found.append(name)
  return ', '.join(found)


def fmt_size(size):
  try:
    size = float(size)
  except (TypeError, ValueError):
    return ''
  units = ["B", "KB", "MB", "GB", "TB"]
  i = 0
  while size >= 1024 and i < len(units) - 1:
    size /= 1024
    i += 1
  return "%.2f%s" % (size, units[i])


def fmt_duration(seconds):
  if not seconds:
    return ''
  h, rest = divmod(int(seconds), 3600)
  m, s = divmod(rest, 60)
  if h:
    return f"{h}h{m}m{s}s"
  if m:
    return f"{m}m{s}s"
  return f"{s}s"


_EMPTY_FIELD = re.compile(r'^(?:file\s+)?(?:duration|lang|language)\s*:\s*(?:n/a|unknown|none)?$', re.I)


def tidy_caption(text, title):
  """Drop empty 'Lang :' / 'File Duration :' lines (no language in the name -> no Lang line)
  and any repeat of the file name, so the name shows only once."""
  key = re.sub(r'[\s_.]+', ' ', (title or '')).strip().lower()
  out, seen = [], False
  for line in (text or '').splitlines():
    plain = re.sub(r'<[^>]+>', '', _html.unescape(line)).strip()
    if _EMPTY_FIELD.match(plain):
      continue
    if key and re.sub(r'[\s_.]+', ' ', plain).strip().lower() == key:
      if seen:
        continue
      seen = True
    if not plain and out and not out[-1].strip():
      continue
    out.append(line.rstrip())
  return '\n'.join(out).strip()


def custom_caption(msg, caption):
  """Caption for the copied message. Never contains links or @tags.
  Videos / documents / audio get:  file name, duration, language, brand line, size.
  If a custom caption is saved in /settings it is used instead ({filename} {size} {duration} {lang} {caption})."""
  if not msg.media:
    return None
  kind = msg.media.value
  obj = getattr(msg, kind, None)
  raw = msg.caption
  cleaned_html = clean_text(raw.html) if raw else ''
  if kind in ('video', 'document', 'audio') and obj:
    name = clean_filename(getattr(obj, 'file_name', None))
    plain = clean_text(str(raw)) if raw else ''
    title = name or (plain.splitlines()[0] if plain else '')
    duration = fmt_duration(getattr(obj, 'duration', None))
    size = fmt_size(getattr(obj, 'file_size', None))
    lang = detect_lang(title) or detect_lang(plain) or DEFAULT_LANG
    use_saved = caption and (not IGNORE_OLD_SAVED_CAPTION or '{duration}' in caption or '{lang}' in caption)
    if use_saved:
      try:
        return tidy_caption(caption.format(filename=_html.escape(title), size=size, duration=duration,
                                           lang=lang, caption=cleaned_html), title)
      except Exception as e:
        key = repr(e)
        if key not in _CAPTION_WARNED:
           _CAPTION_WARNED.add(key)
           logger.warning(f"The saved custom caption cannot be used ({e!r}), the default caption is used instead. Check it in /settings.")
    lines = []
    if title:
      lines += [_html.escape(title), '']
    if duration:
      lines.append(f"File Duration : {duration}")
    if lang:
      lines.append(f"Lang : {lang}")
    if CAPTION_BRAND:
      lines.append(CAPTION_BRAND)
    if size:
      lines.append(f"File Size : {size}")
    return '\n'.join(lines).strip()
  return cleaned_html if raw else None


def get_size(size):
  units = ["Bytes", "KB", "MB", "GB", "TB", "PB", "EB"]
  size = float(size)
  i = 0
  while size >= 1024.0 and i < len(units):
     i += 1
     size /= 1024.0
  return "%.2f %s" % (size, units[i]) 

def media(msg):
  if msg.media:
     media = getattr(msg, msg.media.value, None)
     if media:
        return getattr(media, 'file_id', None)
  return None 

def TimeFormatter(milliseconds: int) -> str:
    seconds, milliseconds = divmod(int(milliseconds), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    tmp = ((str(days) + "d, ") if days else "") + \
        ((str(hours) + "h, ") if hours else "") + \
        ((str(minutes) + "m, ") if minutes else "") + \
        ((str(seconds) + "s, ") if seconds else "") + \
        ((str(milliseconds) + "ms, ") if milliseconds else "")
    return tmp[:-2]

def retry_btn(id):
    return InlineKeyboardMarkup([[InlineKeyboardButton('♻️ Rᴇᴛʀʏ ♻️', f"start_public_{id}")]])




@Client.on_callback_query(filters.regex(r'^terminate_frwd$'))
async def terminate_frwding(bot, m):
    user_id = m.from_user.id 
    temp.lock[user_id] = False
    temp.CANCEL[user_id] = True 
    temp.PAUSE[user_id] = False
    await db.del_fwd_job(user_id)   # user stopped it -> do not continue after a restart
    await m.answer("Forwarding Cancelled !", show_alert=True)
          



@Client.on_callback_query(filters.regex(r'^fwrdstatus'))
async def status_msg(bot, msg):
    _, status, est_time, percentage, frwd_id = msg.data.split("#")
    sts = STS(frwd_id)
    if not sts.verify():
       fetched, forwarded, remaining = 0, 0, 0
    else:
       fetched, forwarded = sts.get('fetched'), sts.get('total_files')
       remaining = fetched - forwarded 
    est_time = TimeFormatter(milliseconds=est_time)
    est_time = est_time if (est_time != '' or status not in ['completed', 'cancelled']) else '0 s'
    return await msg.answer(PROGRESS.format(percentage, fetched, forwarded, remaining, status, est_time), show_alert=True)
                  


                  
@Client.on_callback_query(filters.regex(r'^close_btn$'))
async def close(bot, update):
    await update.answer()
    await update.message.delete()
    await update.message.reply_to_message.delete()
