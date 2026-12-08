import os
import re
import html as _html
import sys 
import math
import time
import itertools
import asyncio 
import logging
import aiohttp
import types as _types
from .utils import STS, STATUS
from .taskcfg import get_task_cfg, disabled_types
from .cover import send_with_cover
from . import autodel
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





MAX_TASKS = 3             # forwards one user can run at the same time (Task 1, Task 2, Task 3)

_TASKS = set()
_BY_TID = {}              # forward id -> its background task
_OWNER = {}               # forward id -> user id        (every forward that holds a task number)
_SLOT = {}                # forward id -> task number (1, 2, 3)
_CLIENTS = {}             # user id -> [client, how many of his forwards use it]
_CLIENT_LOCKS = {}        # user id -> lock (his client is started / stopped one at a time)
_HOLDS = set()            # forward ids that hold the client of their user


def user_tids(user):
    """Forward ids of the forwards of this user (running or starting), Task 1 first."""
    return sorted((t for t, u in _OWNER.items() if u == user), key=lambda t: _SLOT.get(t, 0))

def task_no(tid):
    return _SLOT.get(tid)

def next_slot(user):
    """The task number the next forward of this user gets."""
    used = {_SLOT.get(t) for t in user_tids(user)}
    return next(n for n in itertools.count(1) if n not in used)

def take_slot(user, tid, prefer=None):
    """Give this forward the lowest free task number of the user (or the number it had before a restart)."""
    used = {_SLOT.get(t) for t in user_tids(user)}
    n = prefer if (prefer and prefer not in used) else next_slot(user)
    _OWNER[tid] = user
    _SLOT[tid] = n
    return n

def free_slot(tid):
    _OWNER.pop(tid, None)
    _SLOT.pop(tid, None)

def same_forward_running(frm, to):
    """True if this very forward (same source chat -> same target chat) is already running or starting.
    Different sources can forward into the same target chat at the same time."""
    return any((STATUS.get(t) or {}).get('FROM') == frm and (STATUS.get(t) or {}).get('TO') == to for t in _OWNER)

def _free_target(to):
    if to in temp.IS_FRWD_CHAT:
        temp.IS_FRWD_CHAT.remove(to)

def cancel_user_tasks(user):
    """Stop every forward of this user (used when his access is taken away)."""
    for tid in user_tids(user):
        temp.CANCEL[tid] = True
        temp.PAUSE[tid] = False


async def acquire_client(user, tid, _bot):
    """One client (bot / userbot) per user, shared by all of his running forwards.
    A userbot session must not be started twice at the same time, so the forwards of a user share it."""
    lock = _CLIENT_LOCKS.setdefault(user, asyncio.Lock())
    async with lock:
        entry = _CLIENTS.get(user)
        if entry is None:
            client = await start_clone_bot(CLIENT.client(_bot))
            entry = _CLIENTS[user] = [client, 0]
            temp.CLIENTS[user] = client
        if tid not in _HOLDS:
            _HOLDS.add(tid)
            entry[1] += 1
        return entry[0]

async def release_client(user, tid):
    """A forward lets go of the client; the last one stops it."""
    lock = _CLIENT_LOCKS.setdefault(user, asyncio.Lock())
    async with lock:
        if tid not in _HOLDS:
            return
        _HOLDS.discard(tid)
        entry = _CLIENTS.get(user)
        if not entry:
            return
        entry[1] -= 1
        if entry[1] > 0:
            return
        _CLIENTS.pop(user, None)
        temp.CLIENTS.pop(user, None)
        try:
            await entry[0].stop()
        except Exception as e:
            logger.debug(f"[forward {user}] could not stop the client: {e!r}")


@Client.on_callback_query(filters.regex(r'^start_public'))
async def pub_(bot, message):
    user = message.from_user.id
    frwd_id = message.data.split("_")[2]
    if temp.lock.get(user) and str(temp.lock.get(user))=="True":      # /unequify is running
      return await message.answer("Pʟᴇᴀꜱᴇ Wᴀɪᴛ Uɴᴛɪʟ Pʀᴇᴠɪᴏᴜꜱ Tᴀꜱᴋ Cᴏᴍᴩʟᴇᴛᴇ !", show_alert=True)
    sts = STS(frwd_id)
    if not sts.verify():
      await message.answer("Your Are Clicking On My Old Button", show_alert=True)
      return await message.message.delete()
    if frwd_id in _OWNER:
      return await message.answer("This task is already running. Send /show to see it.", show_alert=True)
    i = sts.get(full=True)
    if same_forward_running(i.FROM, i.TO):
      return await message.answer("This source chat is already being forwarded to this target chat. Send /show to see it.", show_alert=True)
    if len(user_tids(user)) >= MAX_TASKS:
      return await message.answer(f"{MAX_TASKS} forwards are running already. Wait until one of them is finished (send /show) and try again.", show_alert=True)
    temp.CANCEL[frwd_id] = False
    temp.PAUSE[frwd_id] = False
    _RECORDED.discard(frwd_id)
    n = take_slot(user, frwd_id)      # reserved at once, so a second click cannot start it twice
    await msg_edit(message.message, f"Tᴀꜱᴋ {n} : Verifying Your Data's, Please Wait.")
    start_task(user, frwd_id, run_with_retry(user, frwd_id, message.message))   # runs in the background: a forward that lasts hours must not hold one of the bot's workers


def start_task(user, tid, coro, slot=None):
    """Run a long job in the background. If it ends with an unexpected error the forward is not left locked."""
    if tid not in _OWNER:
        take_slot(user, tid, slot)
    task = asyncio.create_task(coro)
    _TASKS.add(task)
    _BY_TID[tid] = task
    def done(t):
        _TASKS.discard(t)
        if _BY_TID.get(tid) is t:
            _BY_TID.pop(tid, None)
        if not t.cancelled() and t.exception():
            logger.error(f"Forward {tid} of user {user} ended with an error: {t.exception()!r}")
            _free_target((STATUS.get(tid) or {}).get('TO'))
        if tid in _HOLDS:
            asyncio.ensure_future(release_client(user, tid))
        free_slot(tid)
        for d in (temp.lock, temp.CANCEL, temp.PAUSE, temp.BEAT, _LAST_LOG, _SLEEP_UNTIL, _PENDING, _LAST_SAVE):
            d.pop(tid, None)
    task.add_done_callback(done)
    return task


async def run_forward(user, frwd_id, m, resumed=False):
    """Runs one forward. resumed=True -> continuing a saved forward after a bot restart."""
    sts = STS(frwd_id)
    tid = frwd_id          # everything of this forward (pause, cancel, saved progress ...) belongs to the forward id
    tag = f"{user}/T{task_no(tid)}"
    i = sts.get(full=True)
    slot = task_no(tid)    # Task 1 / 2 / 3: the filters of this task are used (/settings > Filters)
    _bot, caption, forward_tag, data, protect, button = await sts.get_data(user, slot)
    cfg = await get_task_cfg(user, slot)
    if not _bot:
      if resumed:
         await db.del_fwd_job_id(tid)   # no bot any more: nothing to continue with
      return await msg_edit(m, "You Didn't Added Any Bot. Please Add A Bot Using /settings !", wait=True)
    try:
      client = await acquire_client(user, tid, _bot)
    except Exception as e:  
      logger.error(f"[forward {tag}] could not start the bot/userbot: {e!r}")
      if resumed:
         return f"<b>Error :</b>\n<code>{e}</code>"   # tried again by run_with_retry
      return await m.edit(e)
    await msg_edit(m, "Processing...")
    try: 
       await client.get_messages(sts.get("FROM"), sts.get("limit"))
    except Exception as e:
       logger.error(f"[forward {tag}] cannot read the source chat {sts.get('FROM')}: {e!r}")
       text = f"Source Chat May Be A Private Channel / Group. Use Userbot (User Must Be Member Over There) Or  If Make Your [Bot](t.me/{_bot['username']}) An Admin Over There"
       if resumed:
          await stop(client, user, tid, keep_job=True)
          return text   # tried again by run_with_retry
       await msg_edit(m, text, retry_btn(frwd_id), True)
       return await stop(client, user, tid)
    try:
       k = await client.send_message(i.TO, "Tᴇꜱᴛɪɴɢ......")
       await k.delete()
    except Exception as e:
       logger.error(f"[forward {tag}] cannot post in the target chat {i.TO}: {e!r}")
       text = f"Please Make Your [UserBot / Bot](t.me/{_bot['username']}) Admin In Target Channel With Full Permissions"
       if resumed:
          await stop(client, user, tid, keep_job=True)
          return text   # tried again by run_with_retry
       await msg_edit(m, text, retry_btn(frwd_id), True)
       return await stop(client, user, tid)
    await _ensure_titles(client, sts)
    dump = (cfg.get('hdtc_dump') or {}).get('chat_id')
    if dump and dump != i.TO:
       try:
          k = await client.send_message(dump, "Tᴇꜱᴛɪɴɢ......")
          await k.delete()
       except Exception as e:
          logger.error(f"[forward {tag}] cannot post in the HDTC dump channel {dump}: {e!r}")
          text = (f"Please Make Your [UserBot / Bot](t.me/{_bot['username']}) Admin In Your HDTC Dump Channel With Full Permissions "
                  f"(Or Remove It In /settings > Filters > HDTC Dump)")
          if resumed:
             await stop(client, user, tid, keep_job=True)
             return text   # tried again by run_with_retry
          await msg_edit(m, text, retry_btn(frwd_id), True)
          return await stop(client, user, tid)
    temp.forwardings += 1
    await db.add_frwd(user, tid)
    await send(client, user, "♻️ Fᴏʀᴡᴀʀᴅɪɴɢ Rᴇꜱᴜᴍᴇᴅ ᴀꜰᴛᴇʀ ʀᴇꜱᴛᴀʀᴛ" if resumed else "Fᴏʀᴡᴀʀᴅɪɴɢ Sᴛᴀʀᴛᴇᴅ 🗝️")
    if not resumed:
       sts.add(time=True)
    sleep = pick_delay(cfg, _bot['is_bot'])
    await msg_edit(m, "Pʀᴏᴄᴄᴇꜱꜱɪɴɢ...") 
    temp.IS_FRWD_CHAT.append(i.TO)
    temp.lock[tid] = locked = True
    if locked:
        try:
          MSG = []
          pling=0
          pacer = Pacer(tid, sleep)
          sts.pacer = pacer
          disabled = disabled_types(cfg)
          cover_ver = _cover_ver(cfg)
          _note_dump(sts, cfg)
          await save_progress(user, m, sts, force=True)
          await edit(m, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', 10, sts)
          print(f"Starting Forwarding Process... From :{sts.get('FROM')} To: {sts.get('TO')} Totel: {sts.get('limit')} Stats : {sts.get('skip')})")
          logger.info(f"[forward {tag}] {'resumed' if resumed else 'started'} at message {sts.get('fetched')} of {sts.get('limit')}, delay {sleep}s, break {BREAK_SECONDS}s after every {FILES_BEFORE_BREAK} files")
          async for message in client.iter_messages(
            client,
            chat_id=sts.get('FROM'), 
            limit=int(sts.get('limit')), 
            offset=int(sts.get('fetched') or 0)   # = skip at the start, = saved position after a restart
            ):
                temp.BEAT[tid] = time.time()        # sign of life for the stall guard
                if await is_cancelled(client, user, m, sts):
                   return
                await wait_if_paused(user, m, sts)
                if await is_cancelled(client, user, m, sts):
                   return
                if not forward_tag:
                   await save_progress(user, m, sts)   # everything before this message is done
                if temp.SHUTTING_DOWN:
                   await flush_progress(tid)
                   return   # bot is stopping: the next start continues from the saved position
                if pling %20 == 0: 
                   cfg = await get_task_cfg(user, slot)      # settings changed meanwhile (delay, HDTC / PreDVD, dump channel) apply at once
                   sleep = pick_delay(cfg, _bot['is_bot'])
                   pacer.base = float(sleep)
                   disabled = disabled_types(cfg)
                   cover_ver = _cover_ver(cfg)
                   _note_dump(sts, cfg)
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
                dump_to = dump_chat(message, cfg)       # HDTC / PreDVD file + a dump channel is set -> it goes there
                if forward_tag and dump_to:
                   await forward(client, [message.id], m, sts, protect, to=dump_to)   # at once, not in the batch of the other files
                   sts.add('total_files')
                   _add_dumped(sts)
                   await count_forwarded(user, 1)
                   await save_progress(user, m, sts)
                   temp.BEAT[tid] = time.time()
                   await pacer.wait(lambda secs: edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', secs, sts))
                   continue
                if forward_tag:
                   MSG.append(message.id)
                   notcompleted = len(MSG)
                   if notcompleted >= 100:
                      await forward(client, MSG, m, sts, protect)
                      sts.add('total_files', notcompleted)
                      await count_forwarded(user, notcompleted)
                      await save_progress(user, m, sts)
                      await asyncio.sleep(max(10, sleep))
                      MSG = []
                else:
                   new_caption = custom_caption(message, caption)
                   details = {"msg_id": message.id, "media": media(message), "caption": new_caption, 'button': button, "protect": protect}
                   if cover_ver and new_caption and message.media and message.media.value == 'video':
                      details['cover'] = cover_ver        # the video is sent with the cover image of the user
                   if await copy(client, details, m, sts, dump_to):      # False = the file could not be sent (counted as Deleted)
                      sts.add('total_files')
                      if dump_to:
                         _add_dumped(sts)
                      await count_forwarded(user, 1)
                   temp.BEAT[tid] = time.time()
                   await pacer.wait(lambda secs: edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', secs, sts))
          if forward_tag and MSG and not temp.SHUTTING_DOWN:      # the last files (less than 100) are forwarded now
             await forward(client, MSG, m, sts, protect)
             sts.add('total_files', len(MSG))
             await count_forwarded(user, len(MSG))
             MSG = []
        except Exception as e:
            if temp.SHUTTING_DOWN:
               return   # bot is restarting: the saved progress continues after the restart
            logger.error(f"[forward {tag}] error at message {sts.get('fetched')}: {e!r}", exc_info=True)
            _free_target(sts.TO)
            await stop(client, user, tid, keep_job=True)
            return f'<b>Error :</b>\n<code>{e}</code>'   # tried again by run_with_retry
        _free_target(sts.TO)
        logger.info(f"[forward {tag}] completed: sent {sts.get('total_files')}, filtered {sts.get('filtered')}, failed/deleted {sts.get('deleted')}")
        await send(client, user, "Fᴏʀᴡᴀʀᴅɪɴɢ Cᴏᴍᴩʟᴇᴛᴇᴅ 😇")
        await edit(m, 'Completed', "completed", sts) 
        await stop(client, user, tid, status='completed')
            
async def copy(bot, msg, m, sts, to=None):
   """Sends one file to the target chat (or to `to`: the HDTC dump channel)."""
   to = to or sts.get('TO')
   try:                                  
     if msg.get("cover") and msg.get("media") and msg.get("caption"):
        if await send_with_cover(bot, _uid(sts), msg["cover"], to, msg["media"], msg["caption"], msg.get('button'), msg.get("protect")):
           return True            # False = the cover was not possible, the video is sent the normal way below
     if msg.get("media") and msg.get("caption"):
        await bot.send_cached_media(
              chat_id=to,
              file_id=msg.get("media"),
              caption=msg.get("caption"),
              parse_mode=enums.ParseMode.HTML,
              reply_markup=msg.get('button'),
              protect_content=msg.get("protect"))
     else:
        await bot.copy_message(
              chat_id=to,
              from_chat_id=sts.get('FROM'),    
              caption=msg.get("caption"),
              message_id=msg.get("msg_id"),
              parse_mode=enums.ParseMode.HTML,
              reply_markup=msg.get('button'),
              protect_content=msg.get("protect"))
     return True
   except FloodWait as e:
     pacer = getattr(sts, 'pacer', None)
     logger.info(f"[forward {_uid(sts)}] Telegram FloodWait: must wait {e.value}s (after {getattr(pacer, 'count', '?')} files in this round, the bot's own break is after {FILES_BEFORE_BREAK})")
     _add_flood(sts, e.value)
     if pacer:
        pacer.flood(e.value)       # new round of files starts after the wait
     temp.BEAT[sts.id] = time.time() + e.value + 60     # waiting for Telegram is not a stall
     await edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', e.value, sts)
     await asyncio.sleep(e.value + 1)
     await edit(m, 'Pʀᴏɢʀᴇꜱꜱɪɴɢ', 10, sts)
     return await copy(bot, msg, m, sts, to)
   except Exception as e:
     if temp.SHUTTING_DOWN:
        raise   # bot is restarting: don't count this message as lost, it is redone after the restart
     logger.error(f"[forward {_uid(sts)}] could not send message {msg.get('msg_id')} to {to}: {type(e).__name__}: {e}")
     sts.add('deleted')
     return False
        
async def forward(bot, msg, m, sts, protect, to=None):
   try:                             
     await bot.forward_messages(
           chat_id=to or sts.get('TO'),
           from_chat_id=sts.get('FROM'), 
           protect_content=protect,
           message_ids=msg)
   except FloodWait as e:
     logger.info(f"[forward {_uid(sts)}] Telegram FloodWait: must wait {e.value}s (forward-tag mode)")
     _add_flood(sts, e.value)
     temp.BEAT[sts.id] = time.time() + e.value + 60     # waiting for Telegram is not a stall
     await edit(m, 'Progressing', e.value, sts)
     await asyncio.sleep(e.value)
     await edit(m, 'Progressing', 10, sts)
     await forward(bot, msg, m, sts, protect, to)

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

def _decorate(sts, text):
   """Task number and source / target names on top of the status text."""
   no = task_no(sts.id)
   if no:
      text = text.replace("</u></b>", f"</u></b>  <b>•  Tᴀꜱᴋ {no}</b>", 1)
   d = sts.data.get(sts.id) or {}
   info = ""
   if d.get('from_title'):
      info += f"<b>📤 Fʀᴏᴍ :</b> <code>{_html.escape(str(d['from_title']))}</code>\n"
   if d.get('to_title'):
      info += f"<b>📥 Tᴏ :</b> <code>{_html.escape(str(d['to_title']))}</code>\n"
   if d.get('dump_title') or d.get('dumped'):
      info += f"<b>🎬 HDTC / PreDVD Dᴜᴍᴩ :</b> <code>{int(d.get('dumped') or 0)}</code>"
      info += (f"  →  <code>{_html.escape(str(d['dump_title']))}</code>\n" if d.get('dump_title') else "\n")
   if info:
      head, _, rest = text.partition("\n")
      text = head + "\n" + info + rest
   return text

def status_label(status):
   """10 = forwarding, a number = sleeping that many seconds, a text stays as it is."""
   return 'Fᴏʀᴡᴀʀᴅɪɴɢ' if status == 10 else f"Sʟᴇᴇᴩɪɴɢ {status} s" if str(status).isnumeric() else status

def build_status(sts, status):
   """The status text and its numbers (used by the status message and by /show)."""
   i = sts.get(full=True)
   status = status_label(status)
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
   return _decorate(sts, text), status, estimated_total_time, percentage, i

def control_row(tid):
   """Pause / Resume and Cancel buttons of one running forward."""
   paused = temp.PAUSE.get(tid)
   return [InlineKeyboardButton('▶️ Rᴇꜱᴜᴍᴇ' if paused else '⏸ Pᴀᴜꜱᴇ', f"{'resume' if paused else 'pause'}_frwd#{tid}"),
           InlineKeyboardButton('✖️ Cᴀɴᴄᴇʟ ✖️', f'terminate_frwd#{tid}')]

def cancel_markup(tid):
   return InlineKeyboardMarkup([[InlineKeyboardButton('✖️ Cᴀɴᴄᴇʟ ✖️', f'terminate_frwd#{tid}')]])

def task_markup(tid):
   return InlineKeyboardMarkup([[InlineKeyboardButton('🔄 Rᴇꜰʀᴇꜱʜ', f'refresh_frwd#{tid}')], control_row(tid)])

_SLEEP_UNTIL = {}         # forward id -> time when its break (sleep) ends

def _note_status(tid, status):
   """Every status change goes through edit(): remember a break (sleep) so /show can show it too."""
   try:
      n = int(status)
   except (TypeError, ValueError):
      n = 10                 # a text status (paused, completed ...) is not a break
   if n != 10:               # 10 means "forwarding" everywhere in this file
      _SLEEP_UNTIL[tid] = time.time() + n
   else:
      _SLEEP_UNTIL.pop(tid, None)

def live_status(tid):
   """The real status of a forward now: Paused, Sleeping (with the seconds left) or Forwarding."""
   if temp.PAUSE.get(tid):
      return 'Pᴀᴜꜱᴇᴅ ⏸'
   until = _SLEEP_UNTIL.get(tid)
   if until:
      left = math.ceil(until - time.time())
      if left > 0:
         return str(left)    # build_status writes "Sleeping N s"
   return 10

async def edit(msg, title, status, sts, extra=None):
   _note_status(sts.id, status)
   text, status, estimated_total_time, percentage, i = build_status(sts, status)
   button = [[InlineKeyboardButton(title, f'fwrdstatus#{status}#{estimated_total_time}#{percentage}#{i.id}')]]
   if status in ["cancelled", "completed"]:
      button.append(
         [InlineKeyboardButton('◈ Uᴩᴅᴀᴛᴇ ◈', url='https://t.me/trendi_Backup'),
         InlineKeyboardButton('⦿ Sᴜᴩᴩᴏʀᴛ ⦿', url='https://t.me/Goflix_Disscussion')]
         )
      if extra:
         button.extend(extra)
   else:
      button.append(control_row(sts.id))
   await msg_edit(msg, text, InlineKeyboardMarkup(button))

def pause_state(tid):
   return 'Pᴀᴜꜱᴇᴅ ⏸' if temp.PAUSE.get(tid) else 10

def running_sts(tid):
   """The STS of this forward if it is running now, else None."""
   sts = STS(tid) if tid else None
   return sts if (sts and sts.verify() and temp.lock.get(tid)) else None

async def wait_if_paused(user, m, sts):
   """Hold here while the user has paused this forward (Cancel still works)."""
   tid = sts.id
   if not temp.PAUSE.get(tid):
      return
   await save_progress(user, m, sts, force=True)
   await edit(m, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', pause_state(tid), sts)
   while temp.PAUSE.get(tid) and not temp.CANCEL.get(tid) and not temp.SHUTTING_DOWN:
      temp.BEAT[tid] = time.time()
      await asyncio.sleep(2)
   if not temp.CANCEL.get(tid) and not temp.SHUTTING_DOWN:
      await edit(m, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', 10, sts)

def button_tid(q):
   """The forward a button belongs to. Buttons of old messages have no id: they work while only one forward is running."""
   user = q.from_user.id
   tid = q.data.partition('#')[2]
   if tid:
      return tid if _OWNER.get(tid) == user else None
   mine = user_tids(user)
   return mine[0] if len(mine) == 1 else None

NOT_RUNNING = "This forward is not running now. Send /show to see your running forwards."

@Client.on_callback_query(filters.regex(r'^(pause|resume)_frwd(#.*)?$'))
async def pause_resume(bot, q):
   user = q.from_user.id
   tid = button_tid(q)
   sts = running_sts(tid)
   if not sts:
      return await q.answer(NOT_RUNNING, show_alert=True)
   pausing = q.data.startswith('pause')
   temp.PAUSE[tid] = pausing
   try:
      await db.set_fwd_paused(tid, pausing)
   except Exception as e:
      logger.error(f"Could not save pause state: {e}")
   no = task_no(tid)
   await q.answer(f"⏸ Task {no} paused. Press Resume to continue." if pausing else f"▶️ Task {no} resumed")
   if q.message.id in _SHOW_MSGS.get(user, []):          # pressed on a /show message
      it = _item_of(user, q.message.id)
      text = _fresh(it, sts) if it else build_status(sts, live_status(tid))[0]
      if it:
         it['last'] = text
      await msg_edit(q.message, text, task_markup(tid))
   else:                                                 # pressed on the progress message
      await edit(q.message, 'Pʀᴏɢʀᴇꜱꜱꜱɪɴɢ', pause_state(tid), sts)

_SHOW_MSGS = {}           # user id -> ids of the messages the last /show made (the /show itself and the answers)
_SHOW_LOOPS = {}          # user id -> the background job that refreshes those messages
_SHOW_ITEMS = {}          # user id -> the Task messages of the last /show
SHOW_REFRESH_SECONDS = 10 # /show messages update themselves this often
SHOW_REFRESH_MAX = 3600   # ... for this long (the Refresh button still works after that)
SHOW_REFRESH_STATUS_ONLY = True   # True: only the "Current Status" line updates itself (Forwarding / Sleeping N s / Paused),
                                  # the numbers and the ETA change when Refresh is pressed. False: everything updates itself.
_PH = "\u2063STATUS\u2063"       # place of the status line inside a saved /show text

def _render(it, sts):
   """Text of one Task message of /show. With SHOW_REFRESH_STATUS_ONLY the numbers are the ones of the last Refresh."""
   live = live_status(it['tid'])
   if SHOW_REFRESH_STATUS_ONLY and it.get('tpl'):
      return it['tpl'].replace(_PH, status_label(live))
   it['tpl'] = build_status(sts, _PH)[0]
   return it['tpl'].replace(_PH, status_label(live))

def _fresh(it, sts):
   """New numbers (first /show, Refresh button): save them and return the text."""
   it['tpl'] = build_status(sts, _PH)[0]
   return it['tpl'].replace(_PH, status_label(live_status(it['tid'])))

def _item_of(user, message_id):
   for it in _SHOW_ITEMS.get(user, []):
      if it['msg'].id == message_id:
         return it
   return None

async def _auto_refresh(user, items):
   """Keeps the Task messages of the last /show up to date (every SHOW_REFRESH_SECONDS)."""
   started = time.time()
   try:
      while time.time() - started < SHOW_REFRESH_MAX:
         await asyncio.sleep(SHOW_REFRESH_SECONDS)
         if temp.SHUTTING_DOWN:
            return
         alive = False
         for it in items:
            if it['ended']:
               continue
            tid = it['tid']
            sts = running_sts(tid)
            try:
               if sts:
                  alive = True
                  text = _render(it, sts)
                  if text != it.get('last'):        # nothing changed -> nothing to edit
                     await msg_edit(it['msg'], text, task_markup(tid))
                     it['last'] = text
               elif tid in _OWNER:
                  alive = True      # between two tries (it starts again by itself): keep the last text
               else:
                  it['ended'] = True
                  await msg_edit(it['msg'], f"🏁 Tᴀꜱᴋ {it['no']} : Nᴏ Lᴏɴɢᴇʀ Rᴜɴɴɪɴɢ (Fɪɴɪꜱʜᴇᴅ Oʀ Sᴛᴏᴩᴩᴇᴅ)\n\nSᴇɴᴅ /show Tᴏ Sᴇᴇ Yᴏᴜʀ Rᴜɴɴɪɴɢ Fᴏʀᴡᴀʀᴅꜱ", None)
            except Exception as e:            # message deleted by the user, ...
               it['ended'] = True
               logger.debug(f"/show refresh of {user} stopped for one message: {e!r}")
         if not alive:
            return
      for it in items:                        # time is over: say so, the Refresh button still works
         if not it['ended']:
            sts = running_sts(it['tid'])
            if sts:
               try:
                  await msg_edit(it['msg'], _fresh(it, sts) + "\n\n⏹ Auto refresh stopped. Press Refresh or send /show.", task_markup(it['tid']))
               except Exception:
                  pass
   except asyncio.CancelledError:
      raise
   except Exception as e:
      logger.error(f"/show auto refresh of {user} failed: {e!r}")

async def _clear_show(bot, user, chat_id):
   """Delete what the last /show left in the chat, so only the newest /show stays."""
   loop = _SHOW_LOOPS.pop(user, None)
   if loop:
      loop.cancel()
   _SHOW_ITEMS.pop(user, None)
   ids = _SHOW_MSGS.pop(user, [])
   if ids:
      autodel.cancel(chat_id, ids)       # deleted now: no timer needed
      try:
         await bot.delete_messages(chat_id, ids)
      except Exception as e:
         logger.debug(f"Could not delete old /show messages of {user}: {e!r}")

def _forget_show(user, mine):
   """The /show messages were deleted by the auto delete timer: the refresh has nothing to refresh any more."""
   if _SHOW_MSGS.get(user) is mine:
      _SHOW_MSGS.pop(user, None)
      _SHOW_ITEMS.pop(user, None)
      loop = _SHOW_LOOPS.pop(user, None)
      if loop:
         loop.cancel()

def _expire_show(bot, user, chat_id, mine):
   autodel.schedule(bot, chat_id, mine, autodel.SHOW, user, on_delete=lambda: _forget_show(user, mine))

@Client.on_message(filters.private & filters.command(['show', 'status']))
async def show_tasks(bot, message):
   """/show - one status message for every forward that is running now: Task 1, Task 2, Task 3 (only the running ones).
   The messages of the previous /show are deleted first. The progress message of a forward itself is not touched."""
   user = message.from_user.id
   await _clear_show(bot, user, message.chat.id)
   mine = _SHOW_MSGS.setdefault(user, [message.id])      # the next /show deletes this one too
   items = []
   for tid in user_tids(user):
      sts = running_sts(tid)
      if not sts:
         continue
      it = {'tid': tid, 'msg': None, 'no': task_no(tid), 'ended': False}
      text = _fresh(it, sts)
      sent = await message.reply_text(text, reply_markup=task_markup(tid), quote=False)
      mine.append(sent.id)
      it['msg'], it['last'] = sent, text
      items.append(it)
   if items:
      _SHOW_ITEMS[user] = items
      _expire_show(bot, user, message.chat.id, mine)
      loop = asyncio.create_task(_auto_refresh(user, items))
      _SHOW_LOOPS[user] = loop
      loop.add_done_callback(lambda t: _SHOW_LOOPS.pop(user, None) if _SHOW_LOOPS.get(user) is t else None)
      return
   if user_tids(user) or await db.get_user_fwd_jobs(user):
      sent = await message.reply_text("♻️ Your forward is starting (or saved and starting again). Send /show again in a moment.", quote=False)
      mine.append(sent.id)
      return _expire_show(bot, user, message.chat.id, mine)
   autos = await db.auto.count_documents({'user_id': user})
   extra = f"\n\n🔁 Auto forwards running : {autos} (see /autolist)" if autos else ""
   sent = await message.reply_text("No forward is running now. Start one with /forward." + extra, quote=False)
   mine.append(sent.id)
   _expire_show(bot, user, message.chat.id, mine)

@Client.on_callback_query(filters.regex(r'^refresh_frwd(#.*)?$'))
async def refresh_status(bot, q):
   tid = button_tid(q)
   sts = running_sts(tid)
   if not sts:
      return await q.answer(NOT_RUNNING, show_alert=True)
   it = _item_of(q.from_user.id, q.message.id)
   if it:                                   # a /show message: new numbers
      text = _fresh(it, sts)
      it['last'] = text
   else:
      text = build_status(sts, live_status(tid))[0]
   await msg_edit(q.message, text, task_markup(tid))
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

def quality_of(msg):
   """'hdtc' / 'predvd' if the file name or caption says so, else None."""
   if not getattr(msg, 'media', None):
      return None
   obj = getattr(msg, msg.media.value, None)
   text = ' '.join(x for x in (getattr(obj, 'file_name', None), str(msg.caption) if msg.caption else None) if x)
   text = re.sub(r'[\W_]+', ' ', text.lower())
   for kind, pattern in _QUALITY.items():
      if pattern.search(text):
         return kind
   return None

def dump_chat(msg, cfg):
   """Chat id of the user's HDTC dump channel (from /settings > Filters) if this file is HDTC / PreDVD
   and such a channel is set. None = the file goes to the normal target chat."""
   dump = (cfg.get('hdtc_dump') or {}).get('chat_id')
   return dump if dump and quality_of(msg) else None

async def _ensure_titles(client, sts):
   """Names of the source and target chat for the status message (a forward started before this was saved has none)."""
   d = sts.data[sts.id]
   for key, chat in (('from_title', d.get('FROM')), ('to_title', d.get('TO'))):
      if chat and not d.get(key):
         try:
            c = await client.get_chat(chat)
            d[key] = c.title or c.first_name or str(chat)
         except Exception as e:
            logger.debug(f"Could not read the name of chat {chat}: {e!r}")

def _note_dump(sts, cfg):
   """The status shows the HDTC / PreDVD dump line only for a task that has a dump channel."""
   d = sts.data[sts.id]
   dump = cfg.get('hdtc_dump') or {}
   d['dump_title'] = (dump.get('title') or str(dump['chat_id'])) if dump.get('chat_id') else None
   if d['dump_title'] and d.get('dumped') is None:
      d['dumped'] = 0

def _add_flood(sts, seconds):
   """Count a Telegram FloodWait (and the seconds waited) of this forward for /mystats."""
   d = sts.data[sts.id]
   d['floods'] = int(d.get('floods') or 0) + 1
   d['flood_secs'] = int(d.get('flood_secs') or 0) + int(seconds)

def _cover_ver(cfg):
   """Version of the video cover to use (None = no cover): a cover is set and this task has it switched on."""
   return cfg.get('cover_ver') if (cfg.get('has_cover') and cfg.get('cover', True)) else None

def _add_dumped(sts):
   d = sts.data[sts.id]
   d['dumped'] = int(d.get('dumped') or 0) + 1      # shown in the status as "HDTC / PreDVD Dump"

def pick_delay(cfg, is_bot):
   """Seconds to wait between two files: the user's setting, or the default (1 s bot / 10 s userbot)."""
   try:
      d = int(cfg.get('delay') or 0)
   except (TypeError, ValueError):
      d = 0
   return d if d > 0 else (1 if is_bot else 10)

# ---------------- speed control: files in rounds, a break after every round, slows down by itself on FloodWait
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
      self._last = None       # when the last file was sent (the time since then counts as waiting)

   @property
   def delay(self):
      return self.base + self.extra

   def _save(self):
      _PACE[self.user] = {'extra': self.extra, 'rest': self.rest}

   def flood(self, seconds=0):
      self.count = 0          # Telegram already made us wait -> a new round of files starts
      self.calm = 0
      self._last = None
      if not ADAPTIVE_SLOWDOWN:
         return
      self.extra = min(self.extra + 0.5, MAX_EXTRA_DELAY)
      self.rest = min(self.rest + 10, MAX_BREAK_SECONDS)
      self._save()

   async def wait(self, on_break=None):
      """Call after every file that was sent."""
      self.count += 1
      if self.count < FILES_BEFORE_BREAK:
         # the delay is the time between two files: what the send and the saving already took is not waited twice
         spent = (time.monotonic() - self._last) if self._last else 0.0
         await nap(self.user, max(0.0, self.delay - spent), self.watch)
         self._last = time.monotonic()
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
      self._last = time.monotonic()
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

async def is_cancelled(client, user, msg, sts):
   tid = sts.id
   if temp.CANCEL.get(tid)==True:
      logger.info(f"[forward {user}/T{task_no(tid)}] cancelled by the user at message {sts.get('fetched')}, sent {sts.get('total_files')}")
      _free_target(sts.TO)
      await edit(msg, "Cancelled", "completed", sts, extra=[[InlineKeyboardButton('▶️ Cᴏɴᴛɪɴᴜᴇ Lᴀꜱᴛ Tᴀꜱᴋ', f'continue_task#{tid}')]])
      await send(client, user, f"❌ Tᴀꜱᴋ {task_no(tid)} : Fᴏʀᴡᴀʀᴅɪɴɢ Pʀᴏᴄᴇꜱꜱ Cᴀɴᴄᴇʟʟᴇᴅ")
      await stop(client, user, tid, status='stopped')
      return True 
   return False 

_RECORDED = set()         # forward ids whose end is already in the history

async def record_task(user, tid, status):
   """One history record for a forward that ended: completed / stopped (Cancel) / failed. Used by /mystats and /continue."""
   if tid in _RECORDED:
      return
   _RECORDED.add(tid)
   d = STATUS.get(tid) or {}
   start = d.get('start') or 0
   fetched, total = int(d.get('fetched') or 0), int(d.get('total') or 0)
   rec = {'user_id': user, 'frwd_id': tid, 'slot': task_no(tid), 'status': status, 'ended_at': time.time(),
          'run_seconds': max(0.0, time.time() - start) if start else 0.0,
          'forwarded': int(d.get('total_files') or 0), 'duplicate': int(d.get('duplicate') or 0), 'filtered': int(d.get('filtered') or 0),
          'deleted': int(d.get('deleted') or 0), 'dumped': int(d.get('dumped') or 0),
          'floods': int(d.get('floods') or 0), 'flood_secs': int(d.get('flood_secs') or 0),
          'from_chat': d.get('FROM'), 'to_chat': d.get('TO'), 'from_title': d.get('from_title'), 'to_title': d.get('to_title'),
          'fetched': fetched, 'limit': d.get('limit'), 'total': total, 'skip': d.get('skip'),
          'resumable': status in ('stopped', 'failed') and bool(d.get('FROM')) and fetched < total}   # /continue can start it again
   try:
      await db.add_task_record(rec)
   except Exception as e:
      logger.error(f"Could not save the history of forward {tid}: {e}")

async def stop(client, user, tid, keep_job=False, status='failed'):
   """Ends one forward (status: completed / stopped / failed, for /mystats). The client is stopped only when it is the last forward of the user that uses it."""
   await release_client(user, tid)
   await db.rmve_frwd(user, frwd_id=tid)
   await flush_forwarded(user)
   if keep_job:
      await flush_progress(tid)     # the newest position, so the retry / restart continues exactly here
   else:
      _PENDING.pop(tid, None)
      await db.del_fwd_job_id(tid)  # finished / cancelled -> nothing to continue
      temp.PAUSE.pop(tid, None)
      await record_task(user, tid, status)
   temp.forwardings -= 1
   temp.lock[tid] = False 
    
async def send(bot, user, text):
   try:
      await bot.send_message(user, text=text)
   except:
      pass 
     
# ------------------------------------------------------------ keep progress / continue after restart
SAVE_EVERY = 3            # seconds between two database writes of the position of a forward (one write per file made the forward slower)
_PENDING = {}             # forward id -> (user, the position to save)
_LAST_SAVE = {}           # forward id -> time of the last write

async def save_progress(user, m, sts, force=False):
   """Save where this forward is, so it can continue after a bot restart.
   The newest position is always kept in memory and written at most every SAVE_EVERY seconds.
   When the forward stops (pause, error, restart) the newest position is written at once, so nothing is sent twice."""
   tid = sts.id
   if temp.CANCEL.get(tid):
      return
   try:
      snap = dict(sts.data[sts.id])
      start = snap.pop('start', 0)
      _PENDING[tid] = (user, {
         'frwd_id': sts.id,
         'slot': task_no(tid),
         'chat_id': m.chat.id if m else user,
         'msg_id': m.id if m else 0,
         'elapsed': (time.time() - start) if start else 0,
         'paused': bool(temp.PAUSE.get(tid)),
         'sts': snap})
      if force or time.time() - _LAST_SAVE.get(tid, 0) >= SAVE_EVERY:
         await flush_progress(tid)
   except Exception as e:
      logger.error(f"Could not save forward progress: {e}")

async def flush_progress(tid):
   """Write the newest position of this forward now."""
   item = _PENDING.pop(tid, None)
   if not item or temp.CANCEL.get(tid):
      return
   user, job = item
   _LAST_SAVE[tid] = time.time()
   try:
      await db.save_fwd_job(user, job)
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


_LAST_LOG = {}
_CAPTION_WARNED = set()

def log_progress(user, sts, delay):
   """One line in the log about the running forward (at most one per minute)."""
   if time.time() - _LAST_LOG.get(sts.id, 0) < 60:
      return
   _LAST_LOG[sts.id] = time.time()
   total = float(sts.get('total') or 1)
   logger.info(f"[forward {user}/T{task_no(sts.id)}] {min(float(sts.get('fetched')) * 100 / total, 100):.1f}% | message {sts.get('fetched')} of {sts.get('limit')} | "
               f"sent {sts.get('total_files')} | filtered {sts.get('filtered')} | failed/deleted {sts.get('deleted')} | delay {delay}s")

STALL_SECONDS = 300   # a forward that shows no sign of life for this long is stopped and started again from its saved position

_FWD_BUF = {}             # user id -> files forwarded and not yet written to the database
_FWD_LAST = {}            # user id -> time of the last write
_FWD_TIMER = set()        # users that have a delayed write waiting

async def flush_forwarded(user):
   n = _FWD_BUF.pop(user, 0)
   _FWD_LAST[user] = time.time()
   if n:
      try:
         await db.add_forwarded(user, n)
      except Exception as e:
         logger.error(f"Could not count forwarded files: {e}")

async def _flush_later(user):
   await asyncio.sleep(6)
   _FWD_TIMER.discard(user)
   await flush_forwarded(user)

async def count_forwarded(user, count):
   """Add to the number of files this user has forwarded (/stats, /mystats). Written in groups: one database write per file slows the forward down."""
   _FWD_BUF[user] = _FWD_BUF.get(user, 0) + int(count)
   if _FWD_BUF[user] >= 20 or time.time() - _FWD_LAST.get(user, 0) >= 5:
      return await flush_forwarded(user)
   if user not in _FWD_TIMER:        # the last files are counted even if no more files follow
      _FWD_TIMER.add(user)
      asyncio.ensure_future(_flush_later(user))

async def run_guarded(user, frwd_id, m, resumed=False):
   """run_forward + a stall guard: if the forward hangs (network stuck, nothing happens) it is cancelled
   and handed back to run_with_retry, which starts it again from the saved position."""
   temp.BEAT[frwd_id] = time.time()
   task = asyncio.create_task(run_forward(user, frwd_id, m, resumed=resumed))
   try:
      while True:
         done, _ = await asyncio.wait({task}, timeout=min(30, STALL_SECONDS))
         if done:
            return task.result()
         idle = time.time() - temp.BEAT.get(frwd_id, time.time())
         if idle > STALL_SECONDS and not temp.PAUSE.get(frwd_id) and not temp.SHUTTING_DOWN:
            logger.error(f"Forward {user}/T{task_no(frwd_id)} made no progress for {int(idle)} s - starting it again")
            task.cancel()
            await asyncio.wait({task}, timeout=15)
            to = STS(frwd_id).get('TO') if STS(frwd_id).verify() else None
            try:
               await asyncio.wait_for(stop(temp.CLIENTS.get(user), user, frwd_id, keep_job=True), 30)
            except Exception:
               pass
            temp.lock[frwd_id] = False
            _free_target(to)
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
      if temp.SHUTTING_DOWN or temp.CANCEL.get(frwd_id) or not await db.get_fwd_job_id(frwd_id):
         return
      logger.warning(f"Forward {user}/T{task_no(frwd_id)} failed, trying again in {delay}s: {res}")
      await msg_edit(m, f"{res}\n\n♻️ Trying again in {delay} seconds. Press Cancel to stop.", cancel_markup(frwd_id), True)
      for _ in range(delay):
         await asyncio.sleep(1)
         if temp.CANCEL.get(frwd_id) or temp.SHUTTING_DOWN:
            break
      if temp.CANCEL.get(frwd_id) or temp.SHUTTING_DOWN:
         return
      job = await db.get_fwd_job_id(frwd_id)
      if not job:
         return
      STS(frwd_id).restore(job)   # go back to the last saved position
      delay = min(delay * 2, 300)
      resumed = True
   await msg_edit(m, f"{res}\n\nCould not continue. It will try again after the next restart.", None, True)


async def _resume_one(bot, job):
   user, frwd_id = job['user_id'], job['frwd_id']
   try:
      if temp.CANCEL.get(frwd_id) or not await db.get_fwd_job_id(frwd_id):
         return   # the user stopped it in the meantime
      if job.get('chat_id') and job.get('msg_id'):
         m = BotApiMessage(job['chat_id'], job['msg_id'])
      else:
         m = await BotApiMessage.send(user, "♻️ Rᴇꜱᴜᴍɪɴɢ ʏᴏᴜʀ ꜰᴏʀᴡᴀʀᴅ...")
      STS(frwd_id).restore(job)
      temp.PAUSE[frwd_id] = bool(job.get('paused'))
      await run_with_retry(user, frwd_id, m, resumed=True)
   except Exception as e:
      logger.error(f"Could not resume forward {frwd_id} of {user}: {e}")


async def resume_forwards(bot):
   """After a restart: continue every forward that was still running. Only Cancel / finishing removes a forward."""
   await asyncio.sleep(20)
   try:
      jobs = await db.get_fwd_jobs()
   except Exception as e:
      logger.error(f"Could not read saved forwards: {e}")
      return
   for job in jobs:
      if not job.get('frwd_id') or not job.get('user_id'):
         continue
      logger.info(f"Resuming forward {job['frwd_id']} of user {job['user_id']} from message {job.get('sts', {}).get('fetched')}")
      start_task(job['user_id'], job['frwd_id'], _resume_one(bot, job), slot=job.get('slot'))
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


def merge_langs(*texts):
  """Languages found in all the texts (file name, caption ...), each one once: 'Tamil, Hindi'."""
  names = []
  for text in texts:
    for n in detect_lang(text).split(', '):
      if n and n not in names:
        names.append(n)
  return ', '.join(names)


_SIZE_UNITS = {'kb': 1024, 'mb': 1024 ** 2, 'gb': 1024 ** 3, 'tb': 1024 ** 4}
_SIZE_NUM = r'(\d{1,4}(?:[.,]\d{1,2})?)\s?(kb|mb|gb|tb|kib|mib|gib|tib)\b'
_SIZE_LABELED = re.compile(r'size\s*[:\-–=]?\s*' + _SIZE_NUM, re.I)
_SIZE_ANY = re.compile(r'(?<!\w)' + _SIZE_NUM, re.I)


def parse_size(text):
  """Size written in a file name / caption ('Size : 1.4 GB', '700MB') in bytes, or None."""
  m = _SIZE_LABELED.search(text or '') or _SIZE_ANY.search(text or '')
  if not m:
    return None
  unit = m.group(2).lower().replace('ib', 'b')
  try:
    return int(float(m.group(1).replace(',', '.')) * _SIZE_UNITS[unit])
  except (ValueError, KeyError):
    return None


_HMS = r'(\d{1,2}):([0-5]\d)(?::([0-5]\d))?'
_END = r'(?![A-Za-z])'      # the unit ends here (also in '1h45m': a digit may follow)
_WORDS = (r'(?:(\d{1,2})\s*(?:hours|hour|hrs|hr|h)' + _END + r'[\s,.]*)?(?:(\d{1,3})\s*(?:minutes|minute|mins|min|m)' + _END + r'[\s,.]*)?'
          r'(?:(\d{1,2})\s*(?:seconds|second|secs|sec|s)' + _END + r')?')
_DUR_LABEL = re.compile(r'(?:duration|runtime|run\s*time|length)\s*[:\-–=]?\s*', re.I)
_DUR_HMS = re.compile(r'(?<![\d:])' + _HMS + r'(?![\d:])')
_DUR_WORDS = re.compile(r'(?<!\w)' + _WORDS, re.I)


def _dur_words(text):
  """'2h 15m 30s' / '135 min' at the start of text -> seconds (None if there is no such time)."""
  m = _DUR_WORDS.match(text)
  if not m or not any(m.groups()):
    return None
  h, mi, s = (int(x) if x else 0 for x in m.groups())
  return h * 3600 + mi * 60 + s


def parse_duration(text):
  """Duration written in a file name / caption ('Duration : 2h 15m', 'Runtime: 135 min', '01:45:30') in seconds, or None.
  Without a label like 'Duration' only a clear time (1:45:30, 2h 15m) is taken, so '1080p' or '5.1' are never read as a time."""
  text = text or ''
  seconds = None
  for lab in _DUR_LABEL.finditer(text):
    rest = text[lab.end():]
    m = re.match(_HMS, rest)
    if m:
      a, b, c = m.groups()
      seconds = (int(a) * 3600 + int(b) * 60 + int(c)) if c else (int(a) * 60 + int(b))
    else:
      seconds = _dur_words(rest)
    if seconds:
      break
  if not seconds:
    m = next((x for x in _DUR_HMS.finditer(text) if x.group(3)), None)      # 1:45:30
    if m:
      seconds = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
  if not seconds:
    m = re.search(r'(?<!\w)\d{1,2}\s*(?:hours|hour|hrs|hr|h)' + _END + r'[\s,.]*\d{1,3}\s*(?:minutes|minute|mins|min|m)' + _END + r'(?:[\s,.]*\d{1,2}\s*(?:seconds|second|secs|sec|s)' + _END + r')?', text, re.I)   # 2h 15m
    if m:
      seconds = _dur_words(m.group(0))
  return seconds if seconds and 0 < seconds < 48 * 3600 else None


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
    # what Telegram knows about the file first; if it is missing, what the caption or the file name says
    duration = fmt_duration(getattr(obj, 'duration', None) or parse_duration(plain) or parse_duration(name))
    size = fmt_size(getattr(obj, 'file_size', None) or parse_size(plain) or parse_size(name))
    lang = merge_langs(name or title, plain) or DEFAULT_LANG      # languages of the file name AND of the caption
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




@Client.on_callback_query(filters.regex(r'^terminate_frwd(#.*)?$'))
async def terminate_frwding(bot, m):
    tid = button_tid(m)
    if not tid:
        return await m.answer(NOT_RUNNING, show_alert=True)
    temp.CANCEL[tid] = True 
    temp.PAUSE[tid] = False
    await db.del_fwd_job_id(tid)   # user stopped it -> do not continue after a restart
    await m.answer(f"Task {task_no(tid)} : Forwarding Cancelled !", show_alert=True)
          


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
