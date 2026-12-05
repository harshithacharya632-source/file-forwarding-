# Access control: a new user can use the bot only after the owner approves him.
# Owner commands:  /approve <user id>   /revoke <user id>   /pending
# Turn it off with the environment variable NEED_APPROVAL=False

import time
import html
import logging
from pyrogram import Client, filters, StopPropagation
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from database import db
from config import Config, temp
from .regix import BotApiMessage, cancel_user_tasks

logger = logging.getLogger(__name__)

ADMIN_URL = "https://t.me/Goflix_AdminBot"
WAIT_TEXT = ("<b>⏳ Waiting for approval</b>\n\n"
             "Your request was sent to the admin. You can use this bot after the admin approves you.\n"
             "You will get a message here as soon as it is done.")
REJECT_TEXT = "<b>❌ No access</b>\n\nThe admin has not approved your access to this bot."
APPROVED_TEXT = "<b>✅ Approved</b>\n\nThe admin approved you. Send /start to begin."

_last_reply = {}   # user id -> time of the last "waiting" reply (so a user cannot make the bot spam)


def enabled():
    return Config.NEED_APPROVAL and bool(Config.OWNER_ID)


def admin_markup():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🦋 Admin", url=ADMIN_URL)]])


def request_buttons(uid):
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve", callback_data=f"uaccess#approve#{uid}"),
                                  InlineKeyboardButton("❌ Reject", callback_data=f"uaccess#reject#{uid}")]])


def request_text(uid, name, username):
    who = f"@{username}" if username else "no username"
    return (f"<b>🆕 New user request</b>\n\n"
            f"Name : {html.escape(name or '-')}\n"
            f"ID : <code>{uid}</code>\n"
            f"Username : {html.escape(who)}")


async def send(chat_id, text, markup=None):
    """Message through the Bot API, so it also works on a fresh server that does not know the user yet."""
    payload = {'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML', 'disable_web_page_preview': True}
    mk = BotApiMessage._markup(markup)
    if mk:
        payload['reply_markup'] = mk
    try:
        r = await BotApiMessage._call('sendMessage', payload)
        return bool(r.get('ok'))
    except Exception as e:
        logger.error(f"Could not message {chat_id}: {e}")
        return False


async def notify_owners(uid, name, username):
    for owner in Config.OWNER_ID:
        await send(owner, request_text(uid, name, username), request_buttons(uid))


async def revoke_user(uid):
    await db.set_access(uid, False)
    temp.CANCEL[uid] = True        # a running /unequify stops
    temp.PAUSE[uid] = False
    cancel_user_tasks(uid)         # all running forwards stop
    await db.del_fwd_job(uid)      # and do not come back after a restart


# ------------------------------------------------------------------ the gate (runs before every other handler)
# Own handler group (-50): only one handler per group runs, so the gate must not share a group with other handlers.
# A blocked user stops here; for everybody else the update goes on to the normal handlers.
@Client.on_message(filters.private & filters.incoming, group=-50)
async def gate_message(bot, message):
    user = message.from_user
    if not user or not enabled() or user.id in Config.OWNER_ID:
        return
    state = await db.get_access(user.id)
    if state:
        return                                    # approved
    if state is None:                             # first time: ask the owner
        await db.add_pending_user(user.id, user.first_name or '', user.username)
        await notify_owners(user.id, user.first_name, user.username)
        text = WAIT_TEXT
    else:
        doc = await db.get_user(user.id) or {}
        text = REJECT_TEXT if doc.get('rejected') else WAIT_TEXT
    if time.time() - _last_reply.get(user.id, 0) > 30:
        _last_reply[user.id] = time.time()
        await message.reply_text(text, reply_markup=admin_markup(), quote=True)
    raise StopPropagation


@Client.on_callback_query(group=-50)
async def gate_callback(bot, query):
    uid = query.from_user.id
    if not enabled() or uid in Config.OWNER_ID:
        return
    if await db.get_access(uid):
        return
    await query.answer("⏳ Waiting for admin approval.", show_alert=True)
    raise StopPropagation


# ------------------------------------------------------------------ owner: Approve / Reject buttons
@Client.on_callback_query(filters.regex(r'^uaccess#(approve|reject)#\d+$') & filters.user(Config.OWNER_ID))
async def access_decision(bot, query):
    _, action, uid = query.data.split('#')
    uid = int(uid)
    doc = await db.get_user(uid) or {}
    name = doc.get('name') or str(uid)
    label = f"{html.escape(name)} (<code>{uid}</code>)"
    if action == 'approve':
        await db.set_access(uid, True, name)
        await send(uid, APPROVED_TEXT)
        result = f"✅ Approved : {label}"
    else:
        await db.set_access(uid, False, name)
        await send(uid, REJECT_TEXT, admin_markup())
        result = f"❌ Rejected : {label}"
    await query.message.edit_text(result)
    await query.answer("Done")


# ------------------------------------------------------------------ owner commands
def _user_id_arg(message):
    try:
        return int(message.command[1])
    except (IndexError, ValueError):
        return None


@Client.on_message(filters.private & filters.command(['approve']) & filters.user(Config.OWNER_ID))
async def cmd_approve(bot, message):
    uid = _user_id_arg(message)
    if uid is None:
        return await message.reply_text("Use : <code>/approve user_id</code>")
    await db.set_access(uid, True)
    sent = await send(uid, APPROVED_TEXT)
    await message.reply_text(f"✅ Approved <code>{uid}</code>" + ("" if sent else "\n(Could not message him. He has to send /start once.)"))


@Client.on_message(filters.private & filters.command(['revoke', 'unapprove']) & filters.user(Config.OWNER_ID))
async def cmd_revoke(bot, message):
    uid = _user_id_arg(message)
    if uid is None:
        return await message.reply_text("Use : <code>/revoke user_id</code>")
    await revoke_user(uid)
    await send(uid, REJECT_TEXT, admin_markup())
    await message.reply_text(f"🚫 Access removed for <code>{uid}</code>. His running forward is stopped.")


@Client.on_message(filters.private & filters.command(['pending']) & filters.user(Config.OWNER_ID))
async def cmd_pending(bot, message):
    users = await db.get_pending()
    if not users:
        return await message.reply_text("No user is waiting for approval.")
    for u in users[:20]:
        await message.reply_text(request_text(u['id'], u.get('name'), u.get('username')),
                                 reply_markup=request_buttons(u['id']))
    if len(users) > 20:
        await message.reply_text(f"... and {len(users) - 20} more. Approve some, then send /pending again.")
