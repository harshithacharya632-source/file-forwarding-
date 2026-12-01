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

## Commands

| Command | What it does |
|---|---|
| `/start` | Check the bot is alive |
| `/forward` (or `/fwd`) | Forward messages from a channel to your channel |
| `/autoforward` (or `/auto`) | Copy new posts automatically |
| `/autolist` | Show running auto forwards |
| `/autostop` | Stop an auto forward |
| `/unequify` | Delete duplicate files in a channel |
| `/settings` | Add bots, channels, caption, button, filters and more |
| `/reset` | Reset your settings |
| `/ping` | Check bot speed |
| `/donate` | Support the bot |
| `/cancel` | Cancel the step the bot is asking you about |

Owner only (the ids in `OWNER_ID`):

| Command | What it does |
|---|---|
| `/stats` | Bot status and number of users |
| `/broadcast` | Send a message to all users (reply to a message) |
| `/restart` | Restart the bot |
| `/resetall` | Reset the settings of all users |

### Command list for BotFather

Send `/setcommands` to @BotFather and paste:

```
start - Check bot is alive
forward - Forward messages
fwd - Forward messages (short)
autoforward - Auto forward new posts
autolist - Show running auto forwards
autostop - Stop an auto forward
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

Press **Cancel** on the status message to stop a forward.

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
- `Lang` is taken from a language name in the file name. If there is none, the Lang line is left out.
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
| `START_PIC` | no | Image link(s) for the start message, separated by spaces |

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
