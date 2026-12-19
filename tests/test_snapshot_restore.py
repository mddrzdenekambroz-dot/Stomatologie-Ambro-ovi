"""Rehearse copying an encrypted test snapshot to an independent store."""
from contextlib import closing
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import vercel_state


class MemoryStore:
    def __init__(self):
        self.objects = {}

    def read(self, name):
        return self.objects.get(name)

    def write(self, name, payload, expected):
        item = self.objects.get(name)
        if expected != (item[0] if item else None):
            raise vercel_state.Conflict()
        tag = 'v' + str(int(item[0][1:]) + 1 if item else 1)
        self.objects[name] = (tag, payload)
        return tag


class SnapshotRestoreTest(unittest.TestCase):
    def test_isolated_copy_reopens_and_original_store_is_untouched(self):
        main, recovery = MemoryStore(), MemoryStore()
        key = secrets.token_hex(32)
        name = 'portal-v1/development.bin'
        with patch.dict(os.environ, VERCEL_ENV='development', PORTAL_STATE_KEY=key):
            with patch.object(vercel_state, '_Blob', return_value=main), vercel_state.State() as state:
                with closing(sqlite3.connect(state.folder / 'ucty.db')) as conn, conn:
                    conn.execute('CREATE TABLE auth_accounts (admin INTEGER, status TEXT)')
                    conn.execute("INSERT INTO auth_accounts VALUES (1, 'active')")
                with closing(sqlite3.connect(state.folder / 'klinika.db')) as conn, conn:
                    conn.execute('CREATE TABLE synthetic_probe (value TEXT)')
                    conn.execute("INSERT INTO synthetic_probe VALUES ('partial receipt')")
                self.assertTrue(state.commit(bootstrap=True))
            saved = main.objects[name]
            self.assertNotIn(b'partial receipt', saved[1])
            recovery.objects[name] = saved
            with patch.object(vercel_state, '_Blob', return_value=recovery), vercel_state.State() as copy:
                with closing(sqlite3.connect(copy.folder / 'klinika.db')) as conn, conn:
                    self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone(), ('ok',))
                    self.assertEqual(conn.execute('SELECT value FROM synthetic_probe').fetchone(),
                                     ('partial receipt',))
                    conn.execute("UPDATE synthetic_probe SET value = 'recovered only'")
                self.assertTrue(copy.commit())
            self.assertEqual(main.objects[name], saved)
            self.assertNotEqual(recovery.objects[name], saved)
            with (patch.dict(os.environ, PORTAL_STATE_KEY=secrets.token_hex(32)),
                  patch.object(vercel_state, '_Blob', return_value=recovery),
                  self.assertRaises(vercel_state.Unavailable)):
                with vercel_state.State():
                    self.fail('Snapshot opened with the wrong key')
