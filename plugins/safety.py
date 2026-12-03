# Protection against a frozen bot.
#  1. Every ask() prompt gets a time limit. A prompt that nobody answers used to keep one of the bot's
#     workers busy for ever; when all workers were busy the bot stopped answering until a restart.
#  2. A watchdog restarts the bot by itself if it stops answering. Running forwards are saved, so they
#     continue after that restart. Turn it off with the environment variable WATCHDOG=False.

import os
import sys
import json
import time
import asyncio
import logging
import threading
import urllib.request
from pyrogram import Client, StopPropagation
from pyrogram.errors import ListenerTimeout
from config import Config, temp

logger = logging.getLogger(__name__)

ASK_TIMEOUT = 900            # seconds a user has to answer a question of the bot
START_GRACE = 300            # no checks in the first minutes after a start
CHECK_EVERY = 180            # seconds between two health checks
PING_TIMEOUT = 60            # Telegram has to answer a ping within this time
FAILS_BEFORE_RESTART = 3     # bad checks in a row before the restart
QUEUE_LIMIT = 15             # messages waiting for a free worker = the bot is jammed
LOOP_STUCK_SECONDS = 300     # the whole bot blocked for this long -> restart

_beat = time.monotonic()


# ------------------------------------------------------------------ 1. time limit for ask()
def _install_ask_timeout():
    if getattr(Client.ask, '_timeout_patched', False):
        return
    original = Client.ask

    async def ask(self, chat_id, text, *args, timeout=None, **kwargs):
        try:
            return await original(self, chat_id, text, *args, timeout=timeout or ASK_TIMEOUT, **kwargs)
        except ListenerTimeout:
            try:
                await self.send_message(chat_id, "⏱ Time is over. Send the command again to start.")
            except Exception:
                pass
            raise StopPropagation      # ends this handler quietly and frees its worker

    ask._timeout_patched = True
    Client.ask = ask


_install_ask_timeout()


# ------------------------------------------------------------------ 1b. every unexpected error goes to the log
def install_error_logging():
    """Errors that nobody caught (background tasks, threads) are written to the log at once,
    so they show in the Koyeb log with their traceback."""
    def loop_handler(loop, context):
        exc = context.get('exception')
        logger.error("Unhandled error in a background task: %s", context.get('message', ''), exc_info=exc)

    def thread_handler(args):
        logger.error("Unhandled error in thread %s", getattr(args.thread, 'name', '?'),
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    asyncio.get_running_loop().set_exception_handler(loop_handler)
    threading.excepthook = thread_handler


def log_task_errors(task, name):
    """Write an error of a long-living background task to the log as soon as it happens."""
    def done(t):
        if not t.cancelled() and t.exception():
            logger.error("Background task '%s' stopped with an error: %r", name, t.exception(), exc_info=t.exception())
    task.add_done_callback(done)
    return task


# ------------------------------------------------------------------ 2. watchdog
def notify_owners(text):
    for owner in Config.OWNER_ID:
        try:
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{Config.BOT_TOKEN}/sendMessage",
                data=json.dumps({'chat_id': owner, 'text': text}).encode(),
                headers={'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass


def restart(reason):
    """Start the bot again in the same place (like /restart). Saved forwards continue by themselves."""
    if temp.SHUTTING_DOWN:
        return
    logger.error(f"WATCHDOG: {reason} - restarting the bot")
    notify_owners(f"⚠️ The bot looked frozen ({reason}) and restarted by itself.\nRunning forwards continue automatically.")
    os.execl(sys.executable, sys.executable, *sys.argv)


def _thread_watchdog():
    """Own thread: if the main loop stopped ticking, the whole bot is blocked."""
    while True:
        time.sleep(30)
        stuck = time.monotonic() - _beat
        if stuck > LOOP_STUCK_SECONDS:
            restart(f"blocked for {int(stuck)} seconds")


async def _ticker():
    global _beat
    while True:
        _beat = time.monotonic()
        await asyncio.sleep(10)


async def watchdog(bot):
    await asyncio.sleep(START_GRACE)
    fails = jammed = 0
    while True:
        await asyncio.sleep(CHECK_EVERY)
        try:
            queued = bot.dispatcher.updates_queue.qsize()
        except Exception:
            queued = 0
        jammed = jammed + 1 if queued >= QUEUE_LIMIT else 0
        try:
            await asyncio.wait_for(bot.get_me(), PING_TIMEOUT)
            fails = 0
        except Exception as e:
            fails += 1
            logger.error(f"WATCHDOG: Telegram did not answer ({fails}/{FAILS_BEFORE_RESTART}): {e!r}")
        if fails >= FAILS_BEFORE_RESTART:
            restart("no answer from Telegram")
        if jammed >= FAILS_BEFORE_RESTART:
            restart(f"{queued} messages waiting, nobody answers them")


def start_watchdog(bot):
    if not Config.WATCHDOG:
        logger.info("Watchdog is off (WATCHDOG=False)")
        return
    log_task_errors(asyncio.create_task(_ticker()), 'watchdog ticker')
    log_task_errors(asyncio.create_task(watchdog(bot)), 'watchdog')
    threading.Thread(target=_thread_watchdog, name="watchdog", daemon=True).start()
    logger.info("Watchdog started")
