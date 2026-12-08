import os, sys, asyncio, time, html, io
from config import *
from database import *
from .utils import get_readable_time
from translation import *
from pyrogram import filters, Client, enums
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup 
from . import autodel

botStartTime = time.time()


@Client.on_message(filters.private & filters.command(["ping", "p"]))
@autodel.command(autodel.NOTICE)
async def ping(_, message):
    start_t = time.time()
    rm = await message.reply_text("Pinging....", quote=True)
    end_t = time.time()
    time_taken_s = (end_t - start_t) * 1000
    await rm.edit(f"Ping 🔥!\n{time_taken_s:.3f} ms")
    return time_taken_s



async def send_users_stats(message):
    """Every user: id, how many files he forwarded, name."""
    users = [u for u in await db.get_users_stats() if u.get('id')]
    if not users:
        return await message.reply_text("No users yet.")
    rows = sorted(((int(u.get('forwarded') or 0), u['id'], u) for u in users), key=lambda r: (-r[0], r[1]))
    total = sum(r[0] for r in rows)
    lines = []
    for n, uid, u in rows:
        mark = '✅' if u.get('approved', True) else ('❌' if u.get('rejected') else '⏳')
        name = (u.get('name') or '-').replace('\n', ' ')[:16]
        lines.append(f"{mark} {uid:<11} {n:>7}  {name}")
    head = (f"<b>👥 Users : {len(rows)}     📁 Files forwarded : {total}</b>\n"
            f"✅ approved   ⏳ waiting   ❌ no access\n"
            f"<i>Counting started with this version.</i>\n\n")
    chunks, cur, size = [], [], 0
    for line in lines:
        if size + len(line) > 3300:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    chunks.append(cur)
    if len(chunks) > 6:                      # too long for messages -> one text file
        text = "\n".join(["  ID           Files  Name"] + lines)
        bio = io.BytesIO(text.encode())
        bio.name = "users_stats.txt"
        return await message.reply_document(bio, caption=head, parse_mode=enums.ParseMode.HTML)
    for i, chunk in enumerate(chunks):
        body = "\n".join(html.escape(l) for l in chunk)
        title = "   ID           Files  Name\n" if i == 0 else ""
        await message.reply_text((head if i == 0 else "") + f"<pre>{title}{body}</pre>", parse_mode=enums.ParseMode.HTML)


@Client.on_message(filters.command(["stats", "s"]) & filters.user(Config.OWNER_ID))
@autodel.command(autodel.STATS)
async def get_stats(bot, message):
    users_count, bots_count = await db.total_users_bots_count()
    total_channels = await db.total_channels()
    uptime = get_readable_time(time.time() - botStartTime)    
    start_t = time.time()
    st = await message.reply('**Processing The Details.....**')    
    end_t = time.time()
    time_taken_s = (end_t - start_t) * 1000
    await st.edit(text=f"**--Bot Status--** \n\n**⌚ Bot Uptime :** `{uptime}` \n**🐌 Current Ping :** `{time_taken_s:.3f} ms` \n**👭 Total Users :** `{users_count}` \n\n**🤖 Total Bots :** `{bots_count}` \n**✅ Forwarding :** `{temp.forwardings}` \n**🔥 Total Channel :** `{total_channels}` \n**🚫 Banned Users :** `{temp.BANNED_USERS}`")
    await send_users_stats(message)



@Client.on_message(filters.private & filters.command(["donate", "d"]))
@autodel.command(autodel.PAGE)
async def donate(client, message):
	text = "<b>🥲 Thanks For Showing Interest In Donation! ❤️</b> \n\nIf You Like My Bots & Projects, You Can 🎁 Donate Me Any Amount From 10 Rs Upto Your Choice. \n\n<b>🛍 UPI ID:</b> <code>ᴩʟᴇᴀꜱᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ʙᴇʟᴏᴡ🥲</code>"
	keybord = InlineKeyboardMarkup([
        			[InlineKeyboardButton("🦋 Admin",url = "https://t.me/Goflix_AdminBot"), 
        			InlineKeyboardButton("✖️ Close",callback_data = "close_btn") ]])
	await message.reply_text(text = text,reply_markup = keybord)
