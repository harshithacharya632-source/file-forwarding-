"""Video cover.

A user can set one cover image in /settings > Video Cover. A video that is forwarded (copy mode) is then sent again
from Telegram's own copy of the file (nothing is downloaded or uploaded again) with this image as its cover.
If Telegram does not accept it the video is sent the normal way, so no file is ever lost because of the cover.
"""
import io
import logging
import weakref
from pyrogram import raw, utils
from pyrogram.errors import FloodWait
from database import db

logger = logging.getLogger(__name__)

FAILS_BEFORE_OFF = 3                 # after this many failures in a row the cover is not tried again by this client
_INPUT = weakref.WeakKeyDictionary() # client -> {(user, version): the cover as a photo of this client}
_FAILS = weakref.WeakKeyDictionary() # client -> {user: failures in a row}


async def _input_photo(client, user, chat, ver):
    """The cover image as a Telegram photo of this client (uploaded once, then reused)."""
    store = _INPUT.setdefault(client, {})
    if (user, ver) in store:
        return store[(user, ver)]
    data = await db.get_cover(user)
    if not data:
        return None
    bio = io.BytesIO(data)
    bio.name = "cover.jpg"
    uploaded = await client.save_file(bio)
    r = await client.invoke(raw.functions.messages.UploadMedia(
        peer=await client.resolve_peer(chat),
        media=raw.types.InputMediaUploadedPhoto(file=uploaded)))
    photo = r.photo
    for old in [k for k in store if k[0] == user]:      # an older cover of this user is not needed any more
        store.pop(old)
    store[(user, ver)] = raw.types.InputPhoto(id=photo.id, access_hash=photo.access_hash, file_reference=photo.file_reference)
    return store[(user, ver)]


async def send_with_cover(client, user, ver, to, file_id, caption=None, markup=None, protect=None):
    """Send the video `file_id` to `to` with the cover of `user`.
    True  = sent.   False = not possible, the caller sends the file the normal way.   FloodWait is raised."""
    fails = _FAILS.setdefault(client, {})
    if fails.get(user, 0) >= FAILS_BEFORE_OFF:
        return False
    try:
        photo = await _input_photo(client, user, to, ver)
        if not photo:
            return False
        media = utils.get_input_media_from_file_id(file_id)
        if not isinstance(media, raw.types.InputMediaDocument):
            return False
        media.video_cover = photo
        await client.invoke(raw.functions.messages.SendMedia(
            peer=await client.resolve_peer(to),
            media=media,
            random_id=client.rnd_id(),
            noforwards=protect or None,
            reply_markup=await markup.write(client) if markup else None,
            **await utils.parse_text_entities(client, caption or "", client.parse_mode, None)))
        fails[user] = 0
        return True
    except FloodWait:
        raise
    except Exception as e:
        fails[user] = fails.get(user, 0) + 1
        logger.warning(f"[cover {user}] could not send a video with the cover ({fails[user]}/{FAILS_BEFORE_OFF}): {type(e).__name__}: {e}"
                       + (" - the cover is not used any more in this run" if fails[user] >= FAILS_BEFORE_OFF else ""))
        return False
