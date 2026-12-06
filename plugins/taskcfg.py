"""Filter settings for each task (Task 1, Task 2, Task 3).

A user has his default settings (/settings > Filters > Default). On top of that every task slot can have
its own filters. What a task did not change is taken from the default settings.
The HDTC dump channel is only per task: it is never taken from the default settings.
"""
import copy
from database import db

MAX_SLOTS = 3
TYPE_KEYS = ('text', 'document', 'video', 'photo', 'audio', 'voice', 'animation', 'sticker')   # message types of the Filters page
TASK_KEYS = ('forward_tag', 'duplicate', 'hdtc', 'predvd', 'cover')         # taken from the default settings until the task changes them
OWN_ONLY = ('hdtc_dump',)                                          # only what the task has set


def effective(cfg, slot):
    """The settings one task works with: the default settings with the task's own changes on top."""
    eff = copy.deepcopy(cfg)
    own = (cfg.get('tasks') or {}).get(str(slot)) or {}
    for key in TASK_KEYS:
        if key in own:
            eff[key] = own[key]
    eff.setdefault('filters', {})
    for key, value in (own.get('filters') or {}).items():
        eff['filters'][key] = value
    eff['hdtc_dump'] = own.get('hdtc_dump')
    return eff


def disabled_types(cfg):
    """Message types switched OFF (photo, audio ...)."""
    return [str(k) for k, v in (cfg.get('filters') or {}).items() if v is False]


async def _load(user):
    cfg = await db.get_configs(user)
    if 'tasks' not in cfg:
        # first time: the HDTC dump channel that was set before tasks had their own filters belongs to Task 1
        cfg['tasks'] = {}
        dump = cfg.get('hdtc_dump')
        if dump and dump.get('chat_id'):
            cfg['tasks']['1'] = {'hdtc_dump': dump}
            await db.update_configs(user, cfg)
    return cfg


async def get_task_cfg(user, slot):
    """Settings of Task `slot`. slot=None: the default settings."""
    cfg = await _load(user)
    return effective(cfg, slot) if slot else cfg


async def set_task_option(user, slot, key, value):
    cfg = await _load(user)
    own = cfg.setdefault('tasks', {}).setdefault(str(slot), {})
    if key in TYPE_KEYS:
        own.setdefault('filters', {})[key] = value
    else:
        own[key] = value
    await db.update_configs(user, cfg)


async def reset_task(user, slot):
    cfg = await _load(user)
    cfg.setdefault('tasks', {}).pop(str(slot), None)
    await db.update_configs(user, cfg)
