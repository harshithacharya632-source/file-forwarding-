"""Auto delete: the commands of a user and the answers of the bot do not stay in the chat for ever.

- a command (/show 2 min, /mystats and /stats 2 min, /ping, /autolist ...) and everything the bot sent for it are deleted after a while
- a menu (/start 5 min, /settings 10 min): deleted that long after the last click (every click starts the time again)
- /forward: the questions and answers are deleted when the flow is over; the confirm message is kept,
  because it becomes the progress message of the task
- the progress message of a running task and its result are never deleted by this module

A user can switch it off: /settings > Extras Settings > Auto Delete Messages.
The owner can switch it off for everybody with the variable AUTO_DELETE=off.
The times (seconds) can be changed with AUTO_DELETE_SHOW, _STATS, _START, _NOTICE, _PAGE and _MENU.
Timers live in memory: messages that are waiting for deletion when the bot restarts stay in the chat.
"""
import asyncio
import contextvars
import functools
import logging
from os import environ
from pyrogram import Client
from pyrogram.types import Message
from database import db

logger = logging.getLogger(__name__)

ENABLED = environ.get('AUTO_DELETE', 'on').strip().lower() not in ('off', '0', 'false', 'no')
SHOW = int(environ.get('AUTO_DELETE_SHOW', 120))        # /show: the command and the Task messages
STATS = int(environ.get('AUTO_DELETE_STATS', 120))      # /mystats and /stats: the command and the stats message
START = int(environ.get('AUTO_DELETE_START', 300))      # /start: the command and the start message (after the last click)
NOTICE = int(environ.get('AUTO_DELETE_NOTICE', 60))     # short answers, errors, the questions of /forward
PAGE = int(environ.get('AUTO_DELETE_PAGE', 300))        # other pages that are read: /continue, /autolist, /donate ...
MENU = int(environ.get('AUTO_DELETE_MENU', 600))        # /settings: after the last click

_BY_MSG = {}                                            # (chat id, message id) -> its group
_BUCKET = contextvars.ContextVar('autodel_bucket', default=None)


class _Group:
    __slots__ = ('bot', 'chat', 'user', 'ids', 'seconds', 'task', 'on_delete', 'deleting')

    def __init__(self, bot, chat, user, seconds):
        self.bot, self.chat, self.user, self.seconds = bot, chat, user, seconds
        self.ids, self.task, self.on_delete, self.deleting = set(), None, None, False


async def enabled(user):
    """Does this user want his messages deleted? (default: yes)"""
    if not ENABLED:
        return False
    if not user:
        return True
    try:
        return bool((await db.get_configs(user)).get('autodel', True))
    except Exception:
        return True


def schedule(bot, chat_id, ids, seconds, user=None, on_delete=None):
    """Delete these messages of `chat_id` after `seconds`. The same message again = the time starts again."""
    ids = [i for i in ids if i]
    if not ENABLED or not seconds or not ids:
        return None
    g = next((_BY_MSG[(chat_id, i)] for i in ids if (chat_id, i) in _BY_MSG), None)
    if g is None or g.deleting:
        g = _Group(bot, chat_id, user, seconds)
    g.seconds = seconds
    g.ids.update(ids)
    if on_delete:
        g.on_delete = on_delete
    for i in g.ids:
        _BY_MSG[(chat_id, i)] = g
    _restart(g)
    return g


def _restart(g):
    if g.task and not g.deleting:
        g.task.cancel()
    g.task = asyncio.ensure_future(_expire(g))


def touch(chat_id, msg_id):
    """The user used one of these messages (a click on a button): the time starts again."""
    g = _BY_MSG.get((chat_id, msg_id))
    if g and not g.deleting:
        _restart(g)


def _forget(g):
    for i in g.ids:
        if _BY_MSG.get((g.chat, i)) is g:
            _BY_MSG.pop((g.chat, i), None)


def cancel(chat_id, ids):
    """These messages are deleted by somebody else: no timer needed."""
    for i in ids:
        g = _BY_MSG.get((chat_id, i))
        if g and not g.deleting:
            if g.task:
                g.task.cancel()
            _forget(g)


async def _expire(g):
    await asyncio.sleep(g.seconds)           # a new click cancels this sleep (touch)
    g.deleting = True
    try:
        if await enabled(g.user):
            try:
                await g.bot.delete_messages(g.chat, sorted(g.ids))
            except Exception as e:
                logger.debug(f"auto delete: could not delete {sorted(g.ids)} in {g.chat}: {e!r}")
            if g.on_delete:
                try:
                    res = g.on_delete()
                    if asyncio.iscoroutine(res):
                        await res
                except Exception as e:
                    logger.debug(f"auto delete: on_delete failed: {e!r}")
    finally:
        _forget(g)


# ---------------------------------------------------------------- what a handler sent is collected while it runs
def _capture(msg):
    b = _BUCKET.get()
    if b is not None and msg is not None and getattr(msg, 'id', None) and getattr(getattr(msg, 'chat', None), 'id', None) == b['chat'] and msg.id not in b['ids']:
        b['ids'].append(msg.id)


def keep(msg):
    """A message that must stay (the confirm message of /forward is the progress message of the task)."""
    b = _BUCKET.get()
    if b is not None and msg is not None and msg.id in b['ids']:
        b['ids'].remove(msg.id)


def command(after):
    """For a command handler: the command and everything the handler sends in the chat is deleted `after` seconds after the handler is ready."""
    def deco(func):
        @functools.wraps(func)
        async def wrapper(bot, message, *a, **k):
            b = {'chat': message.chat.id, 'user': message.from_user.id if message.from_user else None, 'ids': [message.id]}
            token = _BUCKET.set(b)
            try:
                return await func(bot, message, *a, **k)
            finally:
                _BUCKET.reset(token)
                schedule(bot, b['chat'], b['ids'], after, b['user'])
        return wrapper
    return deco


def callback(after):
    """For a button handler: what the handler sends (questions, answers of a settings flow) is deleted `after` seconds later."""
    def deco(func):
        @functools.wraps(func)
        async def wrapper(bot, query, *a, **k):
            msg = query.message
            b = {'chat': getattr(getattr(msg, 'chat', None), 'id', None) or query.from_user.id, 'user': query.from_user.id, 'ids': []}
            token = _BUCKET.set(b)
            try:
                return await func(bot, query, *a, **k)
            finally:
                _BUCKET.reset(token)
                schedule(bot, b['chat'], b['ids'], after, b['user'])
        return wrapper
    return deco


def _install():
    """Collect what a decorated handler sends. Outside such a handler nothing changes."""
    if getattr(Message.reply_text, '_autodel', False):
        return
    def wrap_message(name):
        orig = getattr(Message, name)
        @functools.wraps(orig)
        async def method(self, *a, **k):
            sent = await orig(self, *a, **k)
            _capture(sent)
            return sent
        method._autodel = True
        setattr(Message, name, method)
    wrap_message('reply_text')
    wrap_message('reply')            # message.reply() is not the same function as reply_text() in every version
    wrap_message('reply_photo')

    orig_send = Client.send_message
    @functools.wraps(orig_send)
    async def send_message(self, chat_id, *a, **k):
        sent = await orig_send(self, chat_id, *a, **k)
        _capture(sent)
        return sent
    Client.send_message = send_message

    for name in ('ask', 'listen'):
        orig = getattr(Client, name, None)
        if orig is None:
            continue
        def make(orig):
            @functools.wraps(orig)
            async def method(self, *a, **k):
                resp = await orig(self, *a, **k)
                _capture(resp)                                  # the answer of the user
                _capture(getattr(resp, 'sent_message', None))   # and the question of the bot
                return resp
            return method
        setattr(Client, name, make(orig))


_install()


# ---------------------------------------------------------------- a click on a message that waits for deletion starts its time again
@Client.on_callback_query(group=-40)
async def _touch_on_click(bot, query):
    msg = query.message
    if msg and getattr(msg, 'chat', None):
        touch(msg.chat.id, msg.id)
