import time
import datetime
from os import environ 
from config import Config
import motor.motor_asyncio
from pymongo import MongoClient


DB_NAME = Config.DB_NAME
DB_URL = Config.DB_URL

try:
    import pytz
    _TZ = pytz.timezone(environ.get('TIMEZONE', 'Asia/Kolkata'))   # "today" in /mystats is the day of this time zone
except Exception:
    _TZ = datetime.timezone.utc

def day_key(days_ago=0):
    """'2026-12-06' (today) / 'days_ago' days earlier, in the TIMEZONE of the bot."""
    return (datetime.datetime.now(_TZ) - datetime.timedelta(days=days_ago)).strftime('%Y-%m-%d')

async def mongodb_version():
    x = MongoClient(Config.DB_URL)
    mongodb_version = x.server_info()['version']
    return mongodb_version

class Database:
    
    def __init__(self, uri, database_name):
        self._client = motor.motor_asyncio.AsyncIOMotorClient(uri)
        self.db = self._client[database_name]
        self.bot = self.db.bots
        self.col = self.db.user
        self.nfy = self.db.notify
        self.chl = self.db.channels 
        self.auto = self.db.autofwd
        self.fjob = self.db.frwdjobs
        self.daily = self.db.forwarded_daily     # user_id + day -> files forwarded that day (/mystats)
        self.thist = self.db.task_history        # one record for every finished forward (/mystats, /continue)
        self.uhist = self.db.unequify_history    # one record for every /unequify run (/mystats)
        self.covers = self.db.video_covers       # the cover image of a user (video cover)
        
    def new_user(self, id, name):
        return dict(
            id = id,
            name = name,
            ban_status=dict(
                is_banned=False,
                ban_reason="",
            ),
        )
      
    async def add_user(self, id, name):
        user = self.new_user(id, name)
        await self.col.insert_one(user)
    
    async def is_user_exist(self, id):
        user = await self.col.find_one({'id':int(id)})
        return bool(user)
    
    async def total_users_bots_count(self):
        bcount = await self.bot.count_documents({})
        count = await self.col.count_documents({})
        return count, bcount

    async def total_channels(self):
        count = await self.chl.count_documents({})
        return count
    
    async def remove_ban(self, id):
        ban_status = dict(
            is_banned=False,
            ban_reason=''
        )
        await self.col.update_one({'id': id}, {'$set': {'ban_status': ban_status}})
    
    async def ban_user(self, user_id, ban_reason="No Reason"):
        ban_status = dict(
            is_banned=True,
            ban_reason=ban_reason
        )
        await self.col.update_one({'id': user_id}, {'$set': {'ban_status': ban_status}})

    async def get_ban_status(self, id):
        default = dict(
            is_banned=False,
            ban_reason=''
        )
        user = await self.col.find_one({'id':int(id)})
        if not user:
            return default
        return user.get('ban_status', default)

    # ---- access: the owner approves every new user
    async def get_access(self, id):
        """True = approved, False = waiting / rejected, None = never seen.
        Users that existed before this feature have no 'approved' field -> they stay approved."""
        user = await self.col.find_one({'id': int(id)})
        if not user:
            return None
        return bool(user.get('approved', True))

    async def get_user(self, id):
        return await self.col.find_one({'id': int(id)})

    async def add_pending_user(self, id, name, username=None):
        user = self.new_user(int(id), name)
        user.update(approved=False, rejected=False, username=username)
        await self.col.insert_one(user)

    async def set_access(self, id, approved, name=None):
        await self.col.update_one(
            {'id': int(id)},
            {'$set': {'approved': bool(approved), 'rejected': not approved},
             '$setOnInsert': {'name': name or '', 'ban_status': {'is_banned': False, 'ban_reason': ''}}},
            upsert=True)

    # ---- how many files each user has forwarded (shown in /stats)
    async def add_forwarded(self, id, count=1):
        await self.col.update_one({'id': int(id)}, {'$inc': {'forwarded': int(count)}})
        await self.daily.update_one({'user_id': int(id), 'day': day_key()}, {'$inc': {'count': int(count)}}, upsert=True)

    async def get_forwarded_stats(self, id):
        """(today, last 7 days, all time) files forwarded by this user."""
        days = [day_key(n) for n in range(7)]
        week = 0
        today = 0
        async for d in self.daily.find({'user_id': int(id), 'day': {'$in': days}}):
            week += int(d.get('count') or 0)
            if d.get('day') == days[0]:
                today = int(d.get('count') or 0)
        user = await self.col.find_one({'id': int(id)}, {'forwarded': 1}) or {}
        return today, week, int(user.get('forwarded') or 0)

    # ---- every finished forward (shown in /mystats, used by /continue)
    async def add_task_record(self, rec):
        await self.thist.insert_one(rec)

    async def get_task_stats(self, id):
        """Sums over all finished forwards of the user: {status: {...}}."""
        out = {}
        pipeline = [{'$match': {'user_id': int(id)}},
                    {'$group': {'_id': '$status', 'tasks': {'$sum': 1}, 'secs': {'$sum': '$run_seconds'}, 'files': {'$sum': '$forwarded'},
                                'dup': {'$sum': '$duplicate'}, 'filtered': {'$sum': '$filtered'}, 'deleted': {'$sum': '$deleted'},
                                'floods': {'$sum': '$floods'}, 'flood_secs': {'$sum': '$flood_secs'}}}]
        async for g in self.thist.aggregate(pipeline):
            out[g['_id']] = g
        return out

    async def get_resumable_tasks(self, id, limit=3):
        """Stopped / failed forwards that can be continued, newest first."""
        cur = self.thist.find({'user_id': int(id), 'resumable': True, 'continued': {'$ne': True}}).sort('ended_at', -1).limit(limit)
        return [t async for t in cur]

    async def get_task_record(self, id, frwd_id):
        return await self.thist.find_one({'user_id': int(id), 'frwd_id': frwd_id}, sort=[('ended_at', -1)])

    async def last_task_for_source(self, id, from_chat):
        return await self.thist.find_one({'user_id': int(id), 'from_chat': from_chat, 'resumable': True, 'continued': {'$ne': True}}, sort=[('ended_at', -1)])

    async def mark_task_continued(self, id, frwd_id):
        await self.thist.update_many({'user_id': int(id), 'frwd_id': frwd_id}, {'$set': {'continued': True}})

    async def add_unequify_record(self, id, deleted):
        await self.uhist.insert_one({'user_id': int(id), 'deleted': int(deleted), 'ended_at': time.time()})

    async def get_unequify_stats(self, id):
        deleted = runs = 0
        async for u in self.uhist.find({'user_id': int(id)}):
            runs += 1
            deleted += int(u.get('deleted') or 0)
        return deleted, runs

    # ---- video cover: one image per user
    async def set_cover(self, id, data):
        await self.covers.update_one({'user_id': int(id)}, {'$set': {'data': bytes(data), 'size': len(data), 'set_at': time.time()}}, upsert=True)

    async def get_cover(self, id):
        doc = await self.covers.find_one({'user_id': int(id)})
        return bytes(doc['data']) if doc and doc.get('data') else None

    async def del_cover(self, id):
        await self.covers.delete_many({'user_id': int(id)})

    async def get_users_stats(self):
        fields = {'id': 1, 'name': 1, 'username': 1, 'forwarded': 1, 'approved': 1, 'rejected': 1}
        return [u async for u in self.col.find({}, fields)]

    async def get_pending(self):
        return [u async for u in self.col.find({'approved': False, 'rejected': {'$ne': True}})]

    async def set_fwd_paused(self, frwd_id, paused):
        await self.fjob.update_one({'frwd_id': frwd_id}, {'$set': {'paused': bool(paused)}})

    async def get_all_users(self):
        return self.col.find({})
    
    async def delete_user(self, user_id):
        await self.col.delete_many({'id': int(user_id)})
 
    async def get_banned(self):
        users = self.col.find({'ban_status.is_banned': True})
        b_users = [user['id'] async for user in users]
        return b_users

    async def update_configs(self, id, configs):
        await self.col.update_one({'id': int(id)}, {'$set': {'configs': configs}})
         
    async def get_configs(self, id):
        default = {
            'caption': None,
            'duplicate': True,
            'forward_tag': False,
            'file_size': 0,
            'size_limit': None,
            'extension': None,
            'keywords': None,
            'protect': None,
            'button': None,
            'db_uri': None,
            'hdtc_dump': None,      # {'chat_id': ..., 'title': ...} = HDTC / PreDVD files go to this channel (default settings, /autoforward)
            'tasks': {},            # own filters of Task 1, 2, 3 (see plugins/taskcfg.py)
            'filters': {
               'poll': True,
               'text': True,
               'audio': True,
               'voice': True,
               'video': True,
               'photo': True,
               'document': True,
               'animation': True,
               'sticker': True
            }
        }
        user = await self.col.find_one({'id':int(id)})
        if user:
            return user.get('configs', default)
        return default 
       
    async def add_bot(self, datas):
       if not await self.is_bot_exist(datas['user_id']):
          await self.bot.insert_one(datas)
    
    async def remove_bot(self, user_id):
       await self.bot.delete_many({'user_id': int(user_id)})
      
    async def get_bot(self, user_id: int):
       bot = await self.bot.find_one({'user_id': user_id})
       return bot if bot else None
                                          
    async def is_bot_exist(self, user_id):
       bot = await self.bot.find_one({'user_id': user_id})
       return bool(bot)
                                          
    async def in_channel(self, user_id: int, chat_id: int) -> bool:
       channel = await self.chl.find_one({"user_id": int(user_id), "chat_id": int(chat_id)})
       return bool(channel)
    
    async def add_channel(self, user_id: int, chat_id: int, title, username):
       channel = await self.in_channel(user_id, chat_id)
       if channel:
         return False
       return await self.chl.insert_one({"user_id": user_id, "chat_id": chat_id, "title": title, "username": username})
    
    async def remove_channel(self, user_id: int, chat_id: int):
       channel = await self.in_channel(user_id, chat_id )
       if not channel:
         return False
       return await self.chl.delete_many({"user_id": int(user_id), "chat_id": int(chat_id)})
    
    async def get_channel_details(self, user_id: int, chat_id: int):
       return await self.chl.find_one({"user_id": int(user_id), "chat_id": int(chat_id)})
       
    async def get_user_channels(self, user_id: int):
       channels = self.chl.find({"user_id": int(user_id)})
       return [channel async for channel in channels]
     
    async def get_filters(self, user_id):
       filters = []
       filter = (await self.get_configs(user_id))['filters']
       for k, v in filter.items():
          if v == False:
            filters.append(str(k))
       return filters
              
    async def add_frwd(self, user_id, frwd_id=None):
       return await self.nfy.insert_one({'user_id': int(user_id), 'frwd_id': frwd_id})
    
    async def rmve_frwd(self, user_id=0, all=False, frwd_id=None):
       if all:
          data = {}
       elif frwd_id:
          data = {'frwd_id': frwd_id}      # one forward of the user
       else:
          data = {'user_id': int(user_id)}
       return await self.nfy.delete_many(data)
    
    async def get_all_frwd(self):
       return self.nfy.find({})

    # ---- running forwards (saved so they continue after a restart). One saved job per forward (a user can run 3 at a time)
    async def save_fwd_job(self, user_id, data):
       await self.fjob.update_one({'frwd_id': data['frwd_id']}, {'$set': {**data, 'user_id': int(user_id)}}, upsert=True)

    async def get_fwd_job_id(self, frwd_id):
       return await self.fjob.find_one({'frwd_id': frwd_id})

    async def get_user_fwd_jobs(self, user_id):
       return [j async for j in self.fjob.find({'user_id': int(user_id)})]

    async def get_fwd_jobs(self):
       return [j async for j in self.fjob.find({})]

    async def del_fwd_job_id(self, frwd_id):
       await self.fjob.delete_many({'frwd_id': frwd_id})

    async def del_fwd_job(self, user_id):
       """All saved forwards of this user."""
       await self.fjob.delete_many({'user_id': int(user_id)})
     
db = Database(DB_URL, DB_NAME)
