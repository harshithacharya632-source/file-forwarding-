# Auto-forward: copies NEW posts from a source channel to your target channel.
# Commands: /autoforward  /autolist  /autostop

import re
import asyncio
import logging
from bson import ObjectId
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait, UserNotParticipant
from pyrogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery,
                            KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove)
from database import db
from config import Config
from .test import CLIENT, parse_buttons
from .regix import custom_caption, media, blocked_quality, settings_filtered, Pacer, count_forwarded, TURBO_MODE, TURBO_REMOVE_CAPTION, TURBO_CAPTIONS, CaptionEditor
from .public import SYD_CHANNELS

logger = logging.getLogger(__name__)

POLL_SECONDS = 30   # how often every source channel is checked
PROBE = 25          # how many message ids ahead are checked each time
MAX_FAILS = 5       # give up on one message after this many failed tries
JOB_TIMEOUT = 900   # one job that hangs longer than this (seconds) is stopped, so it cannot freeze all auto forwards

_cl = CLIENT()
_clients = {}
_fails = {}
_pacers = {}

LINK_REGEX = re.compile(r"(https://)?(t\.me/|telegram\.me/|telegram\.dog/)(c/)?(\d+|[a-zA-Z_0-9]+)/(\d+)$")

ASK_SOURCE = ("<b><u>Set Source Channel</u></b>\n\n"
              "Forward the <b>last message</b> of the source channel to me, or send the link of its last message.\n"
              "From now on every NEW post after it will be copied to your target channel.\n\n"
              "/cancel - cancel this process")


# ------------------------------------------------------------------ helpers
async def get_client(bot, user_id):
    """Client that reads the source channel and posts to the target (the user's saved bot / userbot)."""
    _bot = await db.get_bot(user_id)
    if not _bot:
        return None
    if _bot.get('is_bot') and _bot.get('token') == Config.BOT_TOKEN:
        return bot  # same bot as the main one, no second session needed
    key = _bot.get('token') or _bot.get('session')
    cached = _clients.get(user_id)
    if cached and cached[0] == key and cached[1].is_connected:
        return cached[1]
    client = _cl.client(_bot)
    await client.start()
    _clients[user_id] = (key, client)
    return client


async def missing_channels(bot, user_id):
    out = []
    for channel in SYD_CHANNELS:
        try:
            member = await bot.get_chat_member(channel, user_id)
            if member.status in (enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED):
                out.append(channel)
        except UserNotParticipant:
            out.append(channel)
        except Exception as e:
            logger.warning(f"Could not check membership in {channel}: {e}")
    return out


async def send_one(client, job, m, caption, forward_tag, protect, button, pacer=None):
    to_chat, from_chat = job['to_chat'], job['from_chat']
    while True:
        try:
            if forward_tag:
                await client.forward_messages(chat_id=to_chat, from_chat_id=from_chat,
                                              message_ids=m.id, protect_content=protect)
            else:
                new_caption = custom_caption(m, caption)
                file_id = media(m)
                if file_id and new_caption:
                    await client.send_cached_media(chat_id=to_chat, file_id=file_id, caption=new_caption, parse_mode=enums.ParseMode.HTML,
                                                   reply_markup=button, protect_content=protect)
                else:
                    await client.copy_message(chat_id=to_chat, from_chat_id=from_chat, message_id=m.id,
                                              caption=new_caption, parse_mode=enums.ParseMode.HTML,
                                              reply_markup=button, protect_content=protect)
            return
        except FloodWait as e:
            logger.info(f"[auto {job['user_id']}] Telegram FloodWait: must wait {e.value}s (after {getattr(pacer, 'count', '?')} files in this round)")
            if pacer:
                pacer.flood(e.value)
            await asyncio.sleep(e.value + 1)


def is_filtered(m, disabled):
    """True if the user turned this message type OFF in /settings."""
    for kind in disabled:
        if getattr(m, kind, None):
            return True
    return False


# ------------------------------------------------------------------ watcher
async def process_job(bot, job):
    user_id, last = job['user_id'], job['last_id']
    client = await get_client(bot, user_id)
    if not client:
        return
    msgs = await client.get_messages(job['from_chat'], list(range(last + 1, last + 1 + PROBE)))
    msgs = sorted([m for m in msgs if m and not m.empty], key=lambda x: x.id)
    if not msgs:
        return
    configs = await db.get_configs(user_id)
    disabled = await db.get_filters(user_id)
    button = parse_buttons(configs['button'] if configs['button'] else '')
    base = int(configs.get('delay') or 0) or 1
    pacer = _pacers.get(user_id)
    if not pacer:
        pacer = _pacers[user_id] = Pacer(user_id, base, watch=False)
    pacer.base = float(base)
    sent_n = 0
    if TURBO_MODE and not configs['forward_tag']:
        # TURBO: all new posts go in ONE request, no tag, captions stay as in the source
        kept = [m for m in msgs if not m.service and not settings_filtered(m, configs, disabled) and not blocked_quality(m, configs)]
        ids = [m.id for m in kept]
        try:
            if ids:
                extra = {'remove_caption': True} if TURBO_REMOVE_CAPTION else {}
                res = await client.forward_messages(chat_id=job['to_chat'], from_chat_id=job['from_chat'], message_ids=ids,
                                                    protect_content=configs['protect'], drop_author=True, **extra)
                if TURBO_CAPTIONS and not TURBO_REMOVE_CAPTION:        # then rewrite their captions
                    editor = CaptionEditor(client, job['to_chat'], user_id, watch=False)
                    editor.start()
                    try:
                        editor.add(res, kept, configs['caption'])
                        await editor.drain()
                    finally:
                        await editor.close()
                await count_forwarded(user_id, len(ids))
                logger.info(f"[auto {user_id}] turbo: sent {len(ids)} new file(s) {job['from_chat']} -> {job['to_chat']}")
            await db.auto.update_one({'_id': job['_id']}, {'$set': {'last_id': msgs[-1].id}})
            job['last_id'] = msgs[-1].id
            return
        except FloodWait:
            raise                      # handled by the loop: waits, then the same posts are tried again
        except Exception as e:
            logger.error(f"[auto {user_id}] turbo batch failed ({type(e).__name__}: {e}), sending them one by one")
    for m in msgs:
        if not m.service and not settings_filtered(m, configs, disabled) and not blocked_quality(m, configs):
            try:
                await send_one(client, job, m, configs['caption'], configs['forward_tag'], configs['protect'], button, pacer)
            except Exception as e:
                key = (str(job['_id']), m.id)
                _fails[key] = _fails.get(key, 0) + 1
                logger.error(f"Auto-forward failed (try {_fails[key]}) msg {m.id} {job['from_chat']} -> {job['to_chat']}: {e}")
                if _fails[key] < MAX_FAILS:
                    return  # try again next round, keep the order
                try:
                    await bot.send_message(user_id, f"⚠️ Auto-forward skipped message <code>{m.id}</code> after {MAX_FAILS} failed tries.\n<code>{e}</code>")
                except Exception:
                    pass
            else:
                await count_forwarded(user_id, 1)
                sent_n += 1
        await db.auto.update_one({'_id': job['_id']}, {'$set': {'last_id': m.id}})
        job['last_id'] = m.id
        await pacer.wait()
    if sent_n:
        logger.info(f"[auto {user_id}] sent {sent_n} new file(s) {job['from_chat']} -> {job['to_chat']} (last message {job['last_id']})")


async def auto_forward_loop(bot):
    await asyncio.sleep(15)
    logger.info("Auto-forward watcher started")
    while True:
        try:
            jobs = [j async for j in db.auto.find({})]
            for job in jobs:
                try:
                    if Config.NEED_APPROVAL and (await db.get_access(job['user_id'])) is False:
                        continue   # the owner took this user's access away
                    await asyncio.wait_for(process_job(bot, job), JOB_TIMEOUT)
                except asyncio.TimeoutError:
                    logger.error(f"Auto-forward job hung for {JOB_TIMEOUT} s and was stopped: {job.get('from_chat')} -> {job.get('to_chat')}")
                except FloodWait as e:
                    await asyncio.sleep(e.value + 1)
                except Exception as e:
                    logger.error(f"Auto-forward job error {job.get('from_chat')} -> {job.get('to_chat')}: {e}")
        except Exception as e:
            logger.error(f"Auto-forward loop error: {e}")
        await asyncio.sleep(POLL_SECONDS)


# ------------------------------------------------------------------ /autoforward
@Client.on_message(filters.private & filters.command(["autoforward", "auto"]))
async def autoforward(bot, message):
    user_id = message.from_user.id
    _bot = await db.get_bot(user_id)
    if not _bot:
        return await message.reply("You didn't add any bot. Please add a bot using /settings !")
    channels = await db.get_user_channels(user_id)
    if not channels:
        return await message.reply_text("Please set a TARGET channel in /settings before using auto forward.")

    not_joined = await missing_channels(bot, user_id)
    if not_joined:
        buttons = [[InlineKeyboardButton(f"✧ Join {c.replace('_', ' ')} ✧", url=f"https://t.me/{c}")] for c in not_joined]
        buttons.append([InlineKeyboardButton("☑ Joined ☑", callback_data="check_subscription")])
        return await message.reply_text("**Sorry, you have to join our channel to use this feature.**",
                                        reply_markup=InlineKeyboardMarkup(buttons))

    # 1) target channel
    if len(channels) > 1:
        btn_data, buttons = {}, []
        for channel in channels:
            buttons.append([KeyboardButton(f"{channel['title']}")])
            btn_data[channel['title']] = channel['chat_id']
        buttons.append([KeyboardButton("cancel")])
        ans = await bot.ask(message.chat.id, "<b><u>Choose Target Chat</u></b>\n\nNew posts will be copied INTO this channel.\n/cancel - cancel",
                            reply_markup=ReplyKeyboardMarkup(buttons, one_time_keyboard=True, resize_keyboard=True))
        if not ans.text or ans.text.startswith(('/', 'cancel')):
            return await message.reply_text("Process cancelled.", reply_markup=ReplyKeyboardRemove())
        to_title = ans.text
        to_chat = btn_data.get(to_title)
        if not to_chat:
            return await message.reply_text("Wrong channel chosen !", reply_markup=ReplyKeyboardRemove())
    else:
        to_chat, to_title = channels[0]['chat_id'], channels[0]['title']

    # 2) source channel + the current last message id (only newer posts will be copied)
    src = await bot.ask(message.chat.id, ASK_SOURCE, reply_markup=ReplyKeyboardRemove())
    if src.text and src.text.startswith('/'):
        return await message.reply("Process cancelled.")
    chat_id, last_msg_id = None, None
    if src.forward_from_chat and src.forward_from_chat.type == enums.ChatType.CHANNEL:
        last_msg_id = src.forward_from_message_id
        chat_id = src.forward_from_chat.username or src.forward_from_chat.id
    elif src.text:
        match = LINK_REGEX.match(src.text.strip().replace("?single", ""))
        if not match:
            return await message.reply("Invalid link.")
        chat_id = match.group(4)
        last_msg_id = int(match.group(5))
        if chat_id.isnumeric():
            chat_id = int("-100" + chat_id)
    if not chat_id or not last_msg_id:
        return await message.reply("Invalid ! Forward a message from a channel, or send a message link.")

    # 3) check access before saving
    wait = await message.reply("Checking access, please wait...")
    try:
        client = await get_client(bot, user_id)
    except Exception as e:
        logger.error(f"[auto {user_id}] could not start the bot/userbot: {e!r}")
        return await wait.edit(f"Could not start your bot/userbot:\n<code>{e}</code>")
    try:
        await client.get_messages(chat_id, last_msg_id)
    except Exception as e:
        logger.error(f"[auto {user_id}] cannot read the source chat {chat_id}: {e!r}")
        return await wait.edit(f"Source channel may be private. Use a Userbot (the account must be a member there) or make your [bot](t.me/{_bot['username']}) an admin there.",
                               disable_web_page_preview=True)
    try:
        k = await client.send_message(to_chat, "Testing......")
        await k.delete()
    except Exception as e:
        logger.error(f"[auto {user_id}] cannot post in the target chat {to_chat}: {e!r}")
        return await wait.edit(f"Please make your [bot / userbot](t.me/{_bot['username']}) an admin in the target channel with permission to post.",
                               disable_web_page_preview=True)
    try:
        from_title = (await bot.get_chat(chat_id)).title
    except Exception:
        from_title = str(chat_id)

    await db.auto.update_one(
        {'user_id': user_id, 'from_chat': chat_id, 'to_chat': to_chat},
        {'$set': {'from_title': from_title, 'to_title': to_title, 'last_id': int(last_msg_id)}},
        upsert=True)
    await wait.edit(f"✅ <b>Auto forward started</b>\n\n<b>From:</b> {from_title}\n<b>To:</b> {to_title}\n\n"
                    f"Every new post after message <code>{last_msg_id}</code> will be copied automatically "
                    f"(checked about every {POLL_SECONDS} seconds).\n\n/autolist - see running jobs\n/autostop - stop a job")


# ------------------------------------------------------------------ /autolist  /autostop
@Client.on_message(filters.private & filters.command("autolist"))
async def autolist(bot, message):
    jobs = [j async for j in db.auto.find({'user_id': message.from_user.id})]
    if not jobs:
        return await message.reply("No auto forward running. Start one with /autoforward")
    text = "<b><u>Auto Forward Jobs</u></b>\n\n" + "\n".join(
        f"• {j['from_title']} ➜ {j['to_title']}  (last id: <code>{j['last_id']}</code>)" for j in jobs)
    await message.reply(text)


@Client.on_message(filters.private & filters.command("autostop"))
async def autostop(bot, message):
    jobs = [j async for j in db.auto.find({'user_id': message.from_user.id})]
    if not jobs:
        return await message.reply("No auto forward running.")
    buttons = [[InlineKeyboardButton(f"✖ {j['from_title']} ➜ {j['to_title']}", callback_data=f"autostop_{j['_id']}")] for j in jobs]
    buttons.append([InlineKeyboardButton("Close", callback_data="close_autostop")])
    await message.reply("Tap a job to stop it:", reply_markup=InlineKeyboardMarkup(buttons))


@Client.on_callback_query(filters.regex(r"^autostop_"))
async def autostop_cb(bot, query: CallbackQuery):
    try:
        oid = ObjectId(query.data.split("_", 1)[1])
    except Exception:
        return await query.answer("Invalid button", show_alert=True)
    res = await db.auto.delete_one({'_id': oid, 'user_id': query.from_user.id})
    await query.answer("Stopped ✅" if res.deleted_count else "Already stopped", show_alert=True)
    await query.message.delete()


@Client.on_callback_query(filters.regex(r"^close_autostop$"))
async def close_autostop(bot, query: CallbackQuery):
    await query.message.delete()
