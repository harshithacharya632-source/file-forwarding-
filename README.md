# File Forwarding Bot

A Telegram bot that copies files and messages from one channel to another.
It works with a normal bot or with your own user account (userbot), so it can also read private channels you are a member of.

## Features

- Forward messages from a public channel to your channel, with or without admin rights
- Forward from a private channel by using a userbot (the account must be a member there)
- Auto forward: new posts in a source channel are copied to your channel by themselves
- Clean caption on every video, document and audio file (see below)
- Custom caption and custom button
- Skip duplicate messages
- Filter message types, and skip files by extension, keyword or size
- A running forward is saved and continues by itself after a bot restart
- Pause and Resume button on a running forward
- Allow or skip HDTC and PreDVD files (buttons in `/settings` > Filters)
- Send HDTC and PreDVD files to a separate **HDTC dump channel** (`/settings` > Filters > HDTC Dump)
- Delay between files (`/settings` > Extra Settings > Delay), to avoid Telegram flood waits
- Up to **3 forwards at the same time** (Task 1, Task 2, Task 3), each with its own status message, Pause and Cancel
- `/show` shows all your running forwards at any time (only the running tasks are listed)
- `/mystats` shows your own statistics: files forwarded today / 7 days / all time, tasks, speed, flood waits
- `/continue` starts a stopped task again from the message where it stopped
- **Video cover**: every user can set a cover image for the videos he forwards (`/settings` > Video Cover)
- New users must be approved by the owner before they can use the bot

## Commands

| Command | What it does |
|---|---|
| `/start` | Check the bot is alive |
| `/forward` (or `/fwd`) | Forward messages from a channel to your channel |
| `/autoforward` (or `/auto`) | Copy new posts automatically |
| `/autolist` | Show running auto forwards |
| `/autostop` | Stop an auto forward |
| `/show` | Show every running forward: Task 1, Task 2, Task 3 (only the running ones), each with Refresh, Pause and Cancel buttons. `/status` does the same |
| `/unequify` | Delete duplicate files in a channel |
| `/settings` | Add bots, channels, caption, button, filters and more |
| `/reset` | Reset your settings |
| `/ping` | Check bot speed |
| `/donate` | Support the bot |
| `/cancel` | Cancel the step the bot is asking you about |

Owner only (the ids in `OWNER_ID`):

| Command | What it does |
|---|---|
| `/stats` | Bot status, then every user with his id, how many files he forwarded, and his status (✅ approved, ⏳ waiting, ❌ no access) |
| `/broadcast` | Send a message to all users (reply to a message) |
| `/restart` | Restart the bot |
| `/resetall` | Reset the settings of all users |
| `/pending` | Show the users waiting for approval, with Approve / Reject buttons |
| `/approve user_id` | Approve a user |
| `/revoke user_id` | Take away a user's access (his running forward is stopped) |

### Command list for BotFather

Send `/setcommands` to @BotFather and paste:

```
start - Check bot is alive
forward - Forward messages
fwd - Forward messages (short)
autoforward - Auto forward new posts
autolist - Show running auto forwards
autostop - Stop an auto forward
show - Show your running forwards (Task 1, 2, 3)
status - Same as /show
mystats - Your statistics
continue - Continue a stopped task
unequify - Delete duplicate files in a channel
settings - Change your settings
reset - Reset your settings
ping - Check bot speed
donate - Support the bot
```

## How to forward

1. Open `/settings`, add your bot (or userbot) and your target channel.
2. Make that bot or account an admin in the target channel.
3. Send `/forward`, then follow the steps: choose the target, send the last message (or its link) of the source channel, and say how many messages to skip.

Press **Pause** on the status message to hold the forward and **Resume** to continue. Press **Cancel** to stop it for good.
If the status message is lost or far up the chat, send `/show` to get it again.

### Up to 3 forwards at the same time

You do not have to wait for a forward to finish. Send `/forward` again and start the next one while the first is running. A user can run **3 forwards at once**; each one is a **Task** (Task 1, 2, 3) with its own status message and its own Pause / Resume / Cancel buttons.

- Send `/show` to get one status message for every running task. If only 2 are running you get 2, if only 1 is running you get 1.
- Every new `/show` deletes the messages of the previous `/show`, so the chat does not fill up.
- The Task messages of `/show` refresh themselves every 10 seconds (until the `/show` messages are deleted, see Auto delete), but only the **Current Status** line: Forwarding, Sleeping (with the seconds left, for example during the break after every 30 files) or Paused. The numbers and the ETA change when you press **Refresh**. A task that has ended is marked as no longer running. In `plugins/regix.py` set `SHOW_REFRESH_STATUS_ONLY = False` to refresh everything by itself, or change `SHOW_REFRESH_SECONDS` / `SHOW_REFRESH_MAX`.
- A task keeps its number until it ends (if Task 1 finishes, Task 2 stays Task 2). A free number is used again by the next forward.
- Every status shows the source and target chat names.
- All forwards of a user use the same bot / userbot, so Telegram's flood limits are shared between the tasks. With 3 tasks each one can get slower or wait more often.
- Different source chats can forward into the **same target chat** at the same time. Only the same source to the same target twice is refused.
- The number of tasks is `MAX_TASKS` in `plugins/regix.py`.
- After a restart all running tasks continue by themselves and keep their task numbers.

## HDTC and PreDVD files

In `/settings` > Filters there are two buttons, **HDTC Files** and **PreDVD Files**:

- ✅ the files are forwarded (this is the default)
- ❌ the files are skipped, they are not forwarded and are counted as "Filtered"

The type is taken from the file name and the caption (for example `HDTC`, `HD-TC`, `PreDVD`, `Pre-DVD`, `PreDVDRip`). It works for `/forward` and `/autoforward`.

### Filters for each task

Every forward runs as Task 1, 2 or 3 and uses the filters of its own task, so three forwards at the same time can have three different sets of filters.

1. `/settings` > **Filters** shows **Task 1**, **Task 2** and **Task 3** (🟢 = a forward is running as that task). The page also shows HDTC, PreDVD and the dump channel of each task.
2. Press a task to open the filters of that task only: forward tag, message types, HDTC, PreDVD, HDTC dump channel and skip duplicate. Set Task 1, then go back and set Task 2 and Task 3.
3. A value you did not change on the page of a task is taken from the **Default** filters (`/settings` > Filters > Default). The default filters are also the ones `/autoforward` uses. **Reset Task** puts a task back to the default filters.
4. The forward that starts takes the lowest free task number (the `/forward` confirm message tells which one), and uses the filters of that task. The same number is shown in the status and in `/show`.

The delay, caption, button, file size, extension, keyword, poll and protect settings stay the same for all tasks.

### HDTC dump channel

On the filters page of a task press **HDTC Dump** to add a separate channel for that task:

1. Press **Add Dump Channel** and forward any message from your dump channel to the bot.
2. Every HDTC and PreDVD file of this task goes to the dump channel. All other files go to the normal target channel. Another task without a dump channel keeps sending these files to its own target.
3. **Change Channel** sets another channel, **Remove** goes back to one target channel.

Good to know:
- A dump channel belongs to one task only. A task never takes it from the default filters. (A dump channel that was set before tasks had their own filters became the dump channel of Task 1.)
- Your bot / userbot must be admin in the dump channel. A forward does not start if it cannot post there.
- The two buttons above still count: if **HDTC Files** is ❌ those files are skipped, they are not sent to the dump channel. Keep them ✅ to get them in the dump channel.
- It works for `/forward` (also with Forward Tag) and `/autoforward`, and the filters are read again while a forward is running.
- The status message of a task shows its source, its target and, if it has a dump channel, how many files went there (`HDTC / PreDVD Dump`).

## Auto delete

The chat does not fill up with old messages. The bot deletes, after a while:

- **`/show`**: the command and the Task messages are deleted after **2 minutes** (the refresh of the Task messages stops with them).
- **`/mystats` and `/stats`**: the command and the stats message are deleted after **2 minutes**.
- **`/start`**: the command and the start message are deleted after **5 minutes**.
- **Other commands** (`/continue`, `/autolist`, `/donate`, `/unequify` ...): the command and the answer after 5 minutes; short answers (`/ping`, `/autostop`) after 1 minute.
- **`/settings`**: 10 minutes after the last click.
- A click on a button of a message starts its time again, so a menu or page is never deleted while it is used.
- **`/forward`**: the questions and your answers are deleted one minute after the confirm message is shown.
- A new `/show` deletes the old `/show` at once.

Never deleted: the **progress message of a running task** (the confirm message of `/forward` becomes the progress message), its result, and the files in your channels.

Each user can switch it off in `/settings` > Extras Settings > **Auto Delete Messages**. The owner can switch it off for all users with `AUTO_DELETE=off`, and change the times (seconds) with `AUTO_DELETE_SHOW`, `AUTO_DELETE_STATS`, `AUTO_DELETE_START`, `AUTO_DELETE_NOTICE`, `AUTO_DELETE_PAGE`, `AUTO_DELETE_MENU`.
The timers are in memory: messages that wait for deletion while the bot restarts stay in the chat.

## My stats (`/mystats`)

Every user gets his own page (also in `/settings` > My Stats):

- **My setup**: bots, userbots, target chats, video cover
- **Forwarded**: files forwarded today, in the last 7 days and all time (the day changes at midnight of `TIMEZONE`, default `Asia/Kolkata`)
- **My tasks**: tasks (completed 🎉, stopped 🛑 by Cancel, failed ❌), tasks running now, total run time, average speed (files per minute), duplicates skipped, filtered out, deleted / empty messages, duplicates deleted by `/unequify`, and FloodWaits (how many and how long the bot had to wait)

Running tasks are counted in the sums too, so a task that runs for days shows up at once. **Refresh** reads the numbers again.

## Continue a stopped task (`/continue`)

When a task ends by **Cancel** (or fails before it is finished) the bot remembers where it stopped.

- The cancelled message gets a **Continue Last Task** button.
- `/continue` (also a button in `/mystats`) lists the last stopped tasks with their position. A button starts a new task of the same source and target chat from the next message, so nothing is sent twice and nothing is missing.
- When you start `/forward` for a chat that has a stopped task, the bot tells you at which message it stopped.
- A task continues once. It starts like every forward (Task number, filters of that task, limit of 3 tasks).

## Video cover

`/settings` > **Video Cover** > **Add Cover**: send an image. From then on every video that is forwarded in copy mode (`/forward`, `/autoforward`) gets this image as its cover.

- The video is not downloaded or uploaded again, the file that is already on Telegram is sent with the cover, so the speed stays the same.
- Only files sent as **video** get a cover, not videos sent as a file / document. **Forward Tag** keeps the original cover.
- The cover can be switched off for one task: `/settings` > Filters > Task N > Video Cover.
- If Telegram does not accept the cover the video is sent the normal way, so no file is lost. After 3 refusals in a row the cover is not tried again in that run (see the log).

## Speed

The forward does less work between two files:

- The delay between files (`/settings` > Delay) is the time between two files. The time the send itself took counts as waiting, so a 1 s delay now means one file per second, not one second after every send.
- The position of a forward is written to the database at most every `SAVE_EVERY` (3) seconds, and at once when the forward is paused, stopped, has an error or the bot restarts. The count of forwarded files is written in groups.
- With **Forward Tag** the files are forwarded in groups of 100 and the last files at the end (before, each of the last 100 files waited 10 seconds).

The break after every `FILES_BEFORE_BREAK` (30) files for `BREAK_SECONDS` (30) is unchanged, because it keeps the bot under Telegram's flood limit. Both numbers are at the top of the speed section in `plugins/regix.py`.

## Delay

`/settings` > Extra Settings > Delay sets the time between two files: Auto (1 second for a bot, 10 seconds for a userbot), or 2, 3, 5, 10, 15, 20, 30 or 60 seconds. A longer delay helps when Telegram makes the bot wait (flood wait). A change applies to a running forward within a few files.

## Speed and breaks

The bot waits the delay between two files, and after every 30 files it takes a 30 second break, so Telegram does not make it wait (flood wait). To change this, edit `FILES_BEFORE_BREAK` and `BREAK_SECONDS` at the top of the speed section in `plugins/regix.py`.

If the bot stops after about 20 files instead of 30, Telegram is stopping it before its own break (Telegram allows only about 20 messages per minute into the same chat). The log shows it: a line `Telegram FloodWait: must wait 37s (after 20 files in this round ...)` means Telegram did it, a line `planned break 30s after 30 files` means the bot did it. To stay under Telegram's limit, set `/settings` > Extra Settings > Delay to 3 s.

## What the log shows

The log (for example the Koyeb log) has these lines, so you can see what the bot is doing:

- `[forward ...] started at message ...` or `resumed at message ...` when a forward starts
- `[forward ...] 12.3% | message ... | sent ...` once a minute while a forward runs
- `Telegram FloodWait: must wait ...` when Telegram makes the bot wait
- `planned break ...` when the bot takes its own break
- `completed ...` or `cancelled by the user ...` when a forward ends
- `[auto ...] sent ... new file(s)` for auto forward

Errors are written to the log too, as lines that start with `ERROR`, with what happened and where:

- `could not send message 6 to -100...: CHAT_WRITE_FORBIDDEN` when one file cannot be sent
- `cannot read the source chat ...` and `cannot post in the target chat ...` with the real reason from Telegram
- `could not start the bot/userbot ...` when a bot token or session does not work
- `error at message ...` with the full traceback when a forward breaks in the middle (it then tries again by itself)
- `Unhandled error in a background task ...` for anything else nobody caught

## Files forwarded per user

Every file a user forwards (`/forward` or `/autoforward`) is counted. The owner sees the numbers in `/stats`. Counting starts with this version, older forwards are not counted. Files that could not be sent are not counted.

## If the bot freezes

- A `/forward` runs in the background, so it does not use up one of the bot's workers.
- Every question the bot asks (for example "send the source channel") waits 15 minutes for the answer. After that the question is closed and the user is told to send the command again.
- A forward that makes no progress for 5 minutes (the network is stuck) is stopped and started again from its saved position. Waiting for Telegram (flood wait) and Pause are not counted as stuck.
- An auto forward job that hangs for 15 minutes is stopped, so it cannot block the other users.
- A watchdog checks the bot every 3 minutes. If Telegram does not answer three times in a row, or messages pile up and nobody answers them, or the whole bot is blocked, the bot restarts itself and the owner gets a message. Running forwards continue by themselves after that restart. Set `WATCHDOG=False` to turn the watchdog off.

## Approval of new users

By default a new user cannot use the bot until the owner approves him:

1. The new user sends any message and gets "Waiting for approval".
2. Every id in `OWNER_ID` gets a message with the name and id, and **Approve** / **Reject** buttons.
3. After Approve the user gets a message and can use the bot. Only that user is approved, not everybody.

Users who were already using the bot before this feature stay approved. Use `/pending`, `/approve user_id` and `/revoke user_id` to manage users. Set `NEED_APPROVAL=False` to turn this off.

## Caption

Videos, documents and audio get this caption:

```
Anbarivu_2022_Tamil_1080p_10bit_DSNP_WEB_DL_6CH_x265_HEVC_mAckGoflix.mkv

File Duration : 2h45m13s
Lang : Tamil
Goflix files
File Size : 1.85GB
```

- The file name is shown once.
- `Lang` is taken from the language names in the file name **and** in the caption (all of them, each once, for example `Tamil, Hindi`). If there is none, the Lang line is left out.
- Duration and size are the ones Telegram knows about the file. If Telegram does not know them (for example a video sent as a document), they are read from the caption (`Duration : 2h 15m`, `Runtime: 135 min`, `Size : 1.4 GB`) or from the file name (`Movie.2h15m.700MB.mkv`).
- Links and @tags are removed.

You can set your own caption in `/settings` > Custom Caption. Available fillings:

| Filling | Meaning |
|---|---|
| `{filename}` | File name |
| `{size}` | File size |
| `{duration}` | File duration |
| `{lang}` | Language (only if the file name has one) |
| `{caption}` | The original caption (cleaned) |

Example:

```
{filename}

File Duration : {duration}
Lang : {lang}
Goflix files
File Size : {size}
```

Lines with an empty duration or language are removed automatically.

## After a restart

- **Forward:** the position is saved after every file. After a restart the forward continues from there and keeps updating the same status message. It stops only when you press Cancel or when it finishes. If something goes wrong (for example the network is down) it waits and tries again by itself. This also works after a restart on a new server (Koyeb, Heroku) where the bot has no saved session. The file being sent at the moment of the restart can be sent a second time.
- **Auto forward:** the last copied message is saved, so it also continues after a restart and catches up with posts made while the bot was off.

## Environment variables

| Name | Required | Meaning |
|---|---|---|
| `API_ID` | yes | Telegram API id |
| `API_HASH` | yes | Telegram API hash |
| `BOT_TOKEN` | yes | Token of the main bot from @BotFather |
| `DB_URL` | yes | MongoDB connection URL |
| `DB_NAME` | no | MongoDB database name (default `cluster0`) |
| `OWNER_ID` | yes | Owner Telegram ids, separated by spaces |
| `BOT_SESSION` | no | Session name (default `forward-bot`) |
| `PORT` | no | Web server port (default `8080`) |
| `WATCHDOG` | no | `True` (default): the bot restarts itself if it freezes. `False`: off |
| `NEED_APPROVAL` | no | `True` (default): the owner must approve new users. `False`: everybody can use the bot |
| `START_PIC` | no | Image link(s) for the start message, separated by spaces |
| `TIMEZONE` | no | Time zone for "today" in `/mystats` (default `Asia/Kolkata`) |
| `AUTO_DELETE` | no | `off`: the bot never deletes messages (see Auto delete). Default: on |
| `AUTO_DELETE_SHOW` | no | Seconds until `/show` and its Task messages are deleted (default `120`) |
| `AUTO_DELETE_STATS` | no | Seconds for `/mystats` and `/stats` (default `120`) |
| `AUTO_DELETE_START` | no | Seconds for `/start` (default `300`) |
| `AUTO_DELETE_NOTICE` | no | Seconds for short answers and the questions of `/forward` (default `60`) |
| `AUTO_DELETE_PAGE` | no | Seconds for other pages like `/continue`, `/autolist` (default `300`) |
| `AUTO_DELETE_MENU` | no | Seconds without a click for `/settings` (default `600`) |

## Run

Docker:

```
docker build -t file-forwarding-bot .
docker run -d --env-file .env file-forwarding-bot
```

Without Docker (Python 3.11):

```
pip install -r requirements.txt
python3 main.py
```

On Heroku or Koyeb the `Procfile` (`web: python3 main.py`) is used. Set the environment variables above in the dashboard.
