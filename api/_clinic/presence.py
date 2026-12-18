"""Short-lived portal presence and per-conversation typing, without drafts or history."""
import base64
import json
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing

from collaboration import check, visible

ONLINE = 55
TYPING = 5
TTL = 70
FIELDS = {'user','tab','seq','mode','room','typing','visible'}


def update(tabs, data, now):
    """Keep a hidden tab briefly to ignore a delayed request from before pagehide."""
    tab = data['tab']
    old = tabs.get(tab)
    room = data['room'] if data['typing'] else 0
    if old and 0 <= now-old[1] < TTL:
        if data['seq'] <= old[0]:
            return tabs
        # A poll that merely reads colleagues' status need not refresh storage.
        if old[2:] == [data['visible'], room] and now-old[1] < (1.3 if room else 20):
            return tabs
    fresh = {k:v for k,v in tabs.items() if k != tab and now-v[1] < TTL}
    while len(fresh) >= 12:
        del fresh[min(fresh, key=lambda k:fresh[k][1])]
    fresh[tab] = [data['seq'], now, data['visible'], room]
    return fresh


def merge(states, own, data, now):
    old = states.get(own, {})
    new = update(old, data, now)
    if new is old:
        return states
    current = {key:tabs for key,tabs in states.items()
               if any(now-v[1] < TTL for v in tabs.values())}
    current[own] = new
    return current


class Memory:
    def __init__(self):
        self.lock = threading.Lock()
        self.states = {}

    def exchange(self, keys, own, data, now):
        with self.lock:
            self.states = merge(self.states, own, data, now)
            return {k:self.states[k] for k in keys if k in self.states}


class Cloud:
    def __init__(self, snapshot):
        self.state = snapshot

    def seal(self, key, value):
        nonce = secrets.token_bytes(12)
        plain = json.dumps(value, separators=(',',':')).encode()
        aad = self.state._aad + b'/presence/' + key.encode()
        return nonce + self.state._cipher.encrypt(nonce, plain, aad)

    def open(self, key, value):
        aad = self.state._aad + b'/presence/' + key.encode()
        return json.loads(self.state._cipher.decrypt(value[:12], value[12:], aad))

    def exchange(self, keys, own, data, now):
        from vercel.cache import RuntimeCache, RuntimeCacheError
        try:
            cache = RuntimeCache(namespace='ambroz-live-v1', strict=True)
            states = {}
            for key in keys:
                raw = cache.get(key)
                if raw:
                    states[key] = self.open(key, base64.b64decode(raw))
            old = states.get(own, {})
            states[own] = new = update(old, data, now)
            if new is not old:
                encoded = base64.b64encode(self.seal(own, new)).decode('ascii')
                cache.set(own, encoded, {'ttl':TTL,'name':'portal-presence'})
            return states
        except RuntimeCacheError:
            return self.fallback(keys, own, data, now)

    def fallback(self, keys, own, data, now):
        # No process-local fallback on serverless workers. Keep the primary snapshot untouched.
        from vercel_state import Conflict
        name = self.state._name.removesuffix('.bin') + '-presence.bin'
        remote = self.state._blob
        for attempt in range(3):
            item = remote.read(name)
            old = self.open(name, item[1]) if item else {}
            new = merge(old, own, data, now)
            if new is not old:
                try:
                    remote.write(name, self.seal(name, new), item[0] if item else None)
                except Conflict:
                    if attempt == 2:
                        raise
                    continue
            return {k:new[k] for k in keys if k in new}


def rooms_for(path, uid):
    rooms = {}
    with closing(sqlite3.connect(path,timeout=3)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_member'").fetchone():
            for room, person in db.execute("""SELECT room,person FROM team_member
                    WHERE room IN (SELECT room FROM team_member WHERE person=?)""",(uid,)):
                rooms.setdefault(room,set()).add(person)
    return rooms


def handle(app, token, user, data):
    uid = user['id']
    check(set(data) == FIELDS and type(data['user']) is int and data['user']==uid,
          'Neplatný účet nebo údaje o připojení.',403)
    mode, room = data['mode'], data['room']
    check(mode in ('ping','chat','assignments','accounts')
          and type(data['tab']) is str and re.fullmatch('[a-f0-9]{24}',data['tab'])
          and type(data['seq']) is int and 0 < data['seq'] < 2**53
          and type(room) is int and 0 <= room < 2**53
          and type(data['visible']) is bool and type(data['typing']) is bool
          and (not room or mode=='chat') and (not data['typing'] or (room and data['visible'])))
    own, sessions = app.auth.presence_sessions(token, only_self=(mode=='ping'))
    check(own in sessions,'Přihlaste se znovu.',401)
    check(mode=='ping' or (mode=='accounts' and user['admin'])
          or (mode in ('chat','assignments') and visible(sessions[own],mode)),
          'K této části portálu nemáte přístup.',403)
    rooms = rooms_for(app.data.path,uid) if mode=='chat' else {}
    check(not room or room in rooms,'Nejste členem této konverzace.',403)
    peers = {k:p['id'] for k,p in sessions.items() if k==own or mode=='accounts'
             or (mode!='ping' and visible(p,mode))}
    now = time.time()
    try:
        states = app.live.exchange(peers.keys(),own,data,now)
    except Exception:
        # A temporary outage must not prevent use of the chat or reveal internal errors.
        return dict(available=False,online=[],typing={})
    online, typing = set(), {}
    if mode!='ping':
        for key,person in peers.items():
            for _,stamp,shown,writing in states.get(key,{}).values():
                if not shown or not -2 <= now-stamp < ONLINE:
                    continue
                online.add(person)
                if (person!=uid and writing and now-stamp < TYPING
                        and person in rooms.get(writing,())):
                    typing.setdefault(str(writing),set()).add(person)
    return dict(available=True,online=sorted(online),typing={k:sorted(v) for k,v in typing.items()})
