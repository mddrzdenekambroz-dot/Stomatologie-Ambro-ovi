"""Local encrypted snapshots with an in-memory blob transport."""
from contextlib import closing
import io
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api' / '_clinic'))
import vercel_state as state


class StateReadTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, VERCEL_ENV='development',
                                     PORTAL_STATE_KEY=secrets.token_hex(32)))
        self.blob = self.enterContext(patch.object(state, '_Blob', autospec=True)).return_value
        self.source = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with closing(sqlite3.connect(self.source / 'ucty.db')) as db, db:
            db.execute('CREATE TABLE auth_accounts (admin INTEGER, status TEXT)')
            db.execute("INSERT INTO auth_accounts VALUES (1, 'active')")
        (self.source / 'klinika.db').write_bytes(b'clinic data')
        (self.source / 'odeslani.key').write_bytes(secrets.token_bytes(32))
        self.load(state._pack(self.source))

    def load(self, plain):
        nonce = secrets.token_bytes(12)
        aad = state._MAGIC + b'portal-v1/development.bin'
        sealed = state._MAGIC + nonce + state._cipher().encrypt(nonce, plain, aad)
        self.blob.read.return_value = ('v1', sealed)

    def test_auth_only_extracts_one_file_and_cannot_commit(self):
        with patch.object(state, 'hashlib') as hashes, state.State(auth_only=True) as snapshot:
            self.assertTrue(snapshot.auth_only)
            self.assertTrue(snapshot.exists)
            self.assertEqual(list(snapshot.folder.iterdir()), [snapshot.folder / 'ucty.db'])
            self.assertEqual((snapshot.folder / 'ucty.db').read_bytes(),
                             (self.source / 'ucty.db').read_bytes())
            hashes.sha256.assert_not_called()
            with self.assertRaises(AttributeError):
                snapshot.auth_only = False
            for bootstrap in (False, True):
                with self.assertRaises(state.Unavailable):
                    snapshot.commit(bootstrap=bootstrap)
        self.assertFalse(snapshot.folder.exists())
        self.blob.write.assert_not_called()

    def test_auth_only_cannot_bootstrap_even_with_a_new_local_owner(self):
        self.blob.read.return_value = None
        with state.State(auth_only=True) as snapshot:
            self.assertFalse(snapshot.exists)
            (snapshot.folder / 'ucty.db').write_bytes((self.source / 'ucty.db').read_bytes())
            with self.assertRaises(state.Unavailable):
                snapshot.commit(bootstrap=True)
        self.blob.write.assert_not_called()

    def assert_rejected(self):
        snapshot = state.State(auth_only=True)
        with self.assertRaises(state.Unavailable), snapshot:
            self.fail('Invalid snapshot was accepted')
        self.assertFalse(snapshot.folder.exists())
        self.blob.write.assert_not_called()

    def test_auth_only_requires_authenticated_data_and_active_owner(self):
        tag, sealed = self.blob.read.return_value
        self.blob.read.return_value = (tag, sealed[:-1] + bytes([sealed[-1] ^ 1]))
        self.assert_rejected()
        with closing(sqlite3.connect(self.source / 'ucty.db')) as db, db:
            db.execute("UPDATE auth_accounts SET status='disabled'")
        self.load(state._pack(self.source))
        self.assert_rejected()

    def test_auth_only_checks_size_and_names_of_skipped_files(self):
        with patch.object(state, 'MAX_SIZE', (self.source / 'ucty.db').stat().st_size):
            self.assert_rejected()
        archive = io.BytesIO(state._pack(self.source))
        with zipfile.ZipFile(archive, 'a') as z:
            z.writestr('unexpected.txt', b'unknown')
        self.load(archive.getvalue())
        self.assert_rejected()

    def test_default_load_still_skips_unchanged_writes_and_uses_etag(self):
        self.blob.write.return_value = 'v2'
        with state.State() as snapshot:
            self.assertFalse(snapshot.auth_only)
            self.assertEqual(state._pack(snapshot.folder), state._pack(self.source))
            self.assertFalse(snapshot.commit())
            self.blob.write.assert_not_called()
            (snapshot.folder / 'klinika.db').write_bytes(b'new data')
            self.assertTrue(snapshot.commit())
            self.assertFalse(snapshot.commit())
        self.blob.write.assert_called_once()
        self.assertEqual(self.blob.write.call_args.args[2], 'v1')
