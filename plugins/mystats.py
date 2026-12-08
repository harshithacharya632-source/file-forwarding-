"""/mystats - the statistics of one user, and /continue - start a stopped task again from where it stopped."""
import time
import logging
import html as _html
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from database import db
from .utils import STS, STATUS
from .test import get_configs
from . import regix
from .regix import user_tids, task_no, msg_edit, MAX_TASKS, _OWNER
from . import autodel

logger = logging.getLogger(__name__)


def _dur(seconds):
    """3d 4h 5m / 4h 5m 3s / 0s"""
    seconds = int(max(0, seconds or 0))
    d, rest = divmod(seconds, 86400)
    h, rest = divmod(rest, 3600)
    m, s = divmod(rest, 60)
    parts = [f"{d}d" if d else "", f"{h}h" if h else "", f"{m}m" if m else "", f"{s}s" if s and not d else ""]
    return " ".join(p for p in parts if p) or "0s"


def _ago(ts):
    s = int(time.time() - (ts or 0))
    return (_dur(s) + " ago") if s >= 60 else "just now"


async def stats_text(user):
    """The /mystats page: setup, files forwarded today / 7 days / all time, and the sums over all tasks of the user."""
    bot = await db.get_bot(user)
    channels = await db.get_user_channels(user)
    cfg = await get_configs(user)
    today, week, total = await db.get_forwarded_stats(user)
    hist = await db.get_task_stats(user)
    uneq_deleted, uneq_runs = await db.get_unequify_stats(user)

    done, stopped, failed = (hist.get(k, {}).get('tasks', 0) for k in ('completed', 'stopped', 'failed'))
    sums = {k: sum(int(h.get(k) or 0) for h in hist.values()) for k in ('secs', 'files', 'dup', 'filtered', 'deleted', 'floods', 'flood_secs')}
    # forwards that are running now are counted too (a task can run for days)
    running = [t for t in user_tids(user) if t in STATUS]
    for tid in running:
        d = STATUS[tid]
        start = d.get('start') or 0
        sums['secs'] += (time.time() - start) if start else 0
        sums['files'] += int(d.get('total_files') or 0)
        sums['dup'] += int(d.get('duplicate') or 0)
        sums['filtered'] += int(d.get('filtered') or 0)
        sums['deleted'] += int(d.get('deleted') or 0)
        sums['floods'] += int(d.get('floods') or 0)
        sums['flood_secs'] += int(d.get('flood_secs') or 0)
    speed = f"{sums['files'] / sums['secs'] * 60:.1f} files/min" if sums['secs'] >= 60 and sums['files'] else "-"
    is_bot = bool(bot and bot.get('is_bot'))
    bots, userbots = (1, 0) if is_bot else ((0, 1) if bot else (0, 0))
    last = (await db.get_resumable_tasks(user, 1)) or [None]
    last = last[0]

    lines = [
        "📈 <b>Mʏ Sᴛᴀᴛꜱ</b>",
        "━━━━━━━━━━━━━━━━━━",
        "",
        "👤 <b>Mʏ Sᴇᴛᴜᴩ</b>",
        f"🤖 Bᴏᴛꜱ › <b>{bots}</b>",
        f"🕵 Uꜱᴇʀʙᴏᴛꜱ › <b>{userbots}</b>",
        f"📢 Tᴀʀɢᴇᴛ Cʜᴀᴛꜱ › <b>{len(channels or [])}</b>",
        f"🖼 Vɪᴅᴇᴏ Cᴏᴠᴇʀ › <b>{'✅ set' if cfg.get('has_cover') else '❌ not set'}</b>",
        "",
        "✅ <b>Fᴏʀᴡᴀʀᴅᴇᴅ</b>",
        f"📅 Tᴏᴅᴀʏ › <b>{today}</b>",
        f"🗓 Lᴀꜱᴛ 7 Dᴀʏꜱ › <b>{week}</b>",
        f"🏁 Aʟʟ Tɪᴍᴇ › <b>{total}</b>",
        "",
        "📈 <b>Mʏ Tᴀꜱᴋꜱ</b>",
        f"🧾 Tᴏᴛᴀʟ › <b>{done + stopped + failed}</b> (🎉 {done} · 🛑 {stopped} · ❌ {failed})",
        f"▶️ Rᴜɴɴɪɴɢ Nᴏᴡ › <b>{len(running)}</b> / {MAX_TASKS}",
        f"⏱ Tᴏᴛᴀʟ Rᴜɴ Tɪᴍᴇ › <b>{_dur(sums['secs'])}</b>",
        f"⚡ Aᴠᴇʀᴀɢᴇ Sᴩᴇᴇᴅ › <b>{speed}</b>",
        f"♻️ Dᴜᴩʟɪᴄᴀᴛᴇꜱ Sᴋɪᴩᴩᴇᴅ › <b>{sums['dup']}</b>",
        f"🔁 Fɪʟᴛᴇʀᴇᴅ Oᴜᴛ › <b>{sums['filtered']}</b>",
        f"🗑 Dᴇʟᴇᴛᴇᴅ / Eᴍᴩᴛʏ › <b>{sums['deleted']}</b>",
        f"🧹 Uɴᴇǫᴜɪꜰʏ Dᴇʟᴇᴛᴇᴅ › <b>{uneq_deleted}</b> in {uneq_runs} task(s)",
        f"😴 FʟᴏᴏᴅWᴀɪᴛꜱ › <b>{sums['floods']}</b> ({_dur(sums['flood_secs'])} waited)",
    ]
    if last:
        lines += ["",
                  f"↪️ <b>Lᴀꜱᴛ Tᴀꜱᴋ</b> ({last.get('status')}, {_ago(last.get('ended_at'))})",
                  f"<code>{_html.escape(str(last.get('from_title') or last.get('from_chat')))}</code> → <code>{_html.escape(str(last.get('to_title') or last.get('to_chat')))}</code>",
                  f"Stopped at message <b>{last.get('fetched')}</b> of {last.get('total')} — /continue"]
    return "\n".join(lines), bool(last)


def stats_buttons(has_last):
    rows = [[InlineKeyboardButton('🔄 Rᴇꜰʀᴇꜱʜ', callback_data='mystats'),
             InlineKeyboardButton('⚙️ Sᴇᴛᴛɪɴɢꜱ', callback_data='settings#main')]]
    if has_last:
        rows.insert(0, [InlineKeyboardButton('▶️ Cᴏɴᴛɪɴᴜᴇ Lᴀꜱᴛ Tᴀꜱᴋ', callback_data='continue_list')])
    return InlineKeyboardMarkup(rows)


@Client.on_message(filters.private & filters.command(['mystats']))
@autodel.command(autodel.STATS)
async def my_stats(bot, message):
    text, has_last = await stats_text(message.from_user.id)
    await message.reply_text(text, reply_markup=stats_buttons(has_last), quote=True)


@Client.on_callback_query(filters.regex(r'^mystats$'))
async def my_stats_button(bot, query):
    text, has_last = await stats_text(query.from_user.id)
    await msg_edit(query.message, text, stats_buttons(has_last))
    await query.answer("Updated")


# ---------------------------------------------------------------- /continue
async def continue_page(user):
    tasks = await db.get_resumable_tasks(user, 3)
    if not tasks:
        return ("No stopped task to continue.\n\nA task that you cancelled (or that failed) can be continued from where it stopped. "
                "Start a new one with /forward."), InlineKeyboardMarkup([[InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='mystats')]])
    lines = ["<b><u>↪️ Cᴏɴᴛɪɴᴜᴇ Lᴀꜱᴛ Tᴀꜱᴋ</u></b>", "", "Choose the task to start again from the message where it stopped:", ""]
    buttons = []
    for i, t in enumerate(tasks, 1):
        src = _html.escape(str(t.get('from_title') or t.get('from_chat')))
        dst = _html.escape(str(t.get('to_title') or t.get('to_chat')))
        pct = int(int(t.get('fetched') or 0) * 100 / max(1, int(t.get('total') or 1)))
        lines.append(f"{i}. <code>{src}</code> → <code>{dst}</code>\n    {t.get('status')} {_ago(t.get('ended_at'))} · message {t.get('fetched')} of {t.get('total')} ({pct}%) · {t.get('forwarded')} sent")
        buttons.append([InlineKeyboardButton(f"▶️ {i}. {str(t.get('from_title') or t.get('from_chat'))[:22]}", callback_data=f"continue_task#{t['frwd_id']}")])
    buttons.append([InlineKeyboardButton('⇇ Bᴀᴄᴋ', callback_data='mystats')])
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


@Client.on_message(filters.private & filters.command(['continue']))
@autodel.command(autodel.PAGE)
async def continue_cmd(bot, message):
    text, markup = await continue_page(message.from_user.id)
    await message.reply_text(text, reply_markup=markup, quote=True)


@Client.on_callback_query(filters.regex(r'^continue_list$'))
async def continue_list(bot, query):
    text, markup = await continue_page(query.from_user.id)
    await msg_edit(query.message, text, markup)
    await query.answer()


@Client.on_callback_query(filters.regex(r'^continue_task#'))
async def continue_task(bot, query):
    """Start a new forward of the same source and target chat, from the message where the old one stopped."""
    user = query.from_user.id
    old_id = query.data.partition('#')[2]
    rec = await db.get_task_record(user, old_id)
    if not rec or not rec.get('resumable') or rec.get('continued'):
        return await query.answer("Nothing to continue here (it was continued already, or it finished).", show_alert=True)
    if len(user_tids(user)) >= MAX_TASKS:
        return await query.answer(f"{MAX_TASKS} forwards are running already. Wait until one of them is finished (send /show) and try again.", show_alert=True)
    new_id = f"{user}-{int(time.time())}"
    while STS(new_id).verify() or new_id in _OWNER:
        new_id += "1"
    STS(new_id).store(rec['from_chat'], rec['to_chat'], int(rec.get('fetched') or 0), int(rec.get('limit') or rec.get('total') or 0),
                      rec.get('from_title'), rec.get('to_title'))
    query.data = f"start_public_{new_id}"
    await regix.pub_(bot, query)           # the same start as the Yes button of /forward (checks, task number, filters of that task)
    if new_id in _OWNER:
        await db.mark_task_continued(user, rec['frwd_id'])
