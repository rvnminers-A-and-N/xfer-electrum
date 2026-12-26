import os
import shutil
import tempfile
import threading
from unittest import mock

from electrum.address_synchronizer import AddressSynchronizer
from electrum.ipfs_db import IPFSDB, IPFSDBReadWriteError

from . import ElectrumTestCase


class TestIPFSDBSingleton(ElectrumTestCase):
    """IPFSDB is one database per process, opened only by the GUI."""

    def setUp(self):
        super().setUp()
        IPFSDB._close_for_tests()
        self.dir = tempfile.mkdtemp(prefix='ipfsdb-test-')
        self.path = os.path.join(self.dir, 'ipfs.json')
        self.raw = os.path.join(self.dir, 'raw')

    def tearDown(self):
        IPFSDB._close_for_tests()
        shutil.rmtree(self.dir, ignore_errors=True)
        super().tearDown()

    def test_not_open_until_initialized(self):
        self.assertFalse(IPFSDB.is_initialized())
        self.assertIsNone(IPFSDB.get_instance_or_none())
        with self.assertRaises(RuntimeError):
            IPFSDB.get_instance()
        IPFSDB.initialize(self.path, self.raw)
        self.assertTrue(IPFSDB.is_initialized())
        self.assertIs(IPFSDB.get_instance(), IPFSDB.get_instance_or_none())

    def test_second_construction_returns_the_same_database(self):
        first = IPFSDB(self.path, self.raw)
        second = IPFSDB(self.path, self.raw)
        self.assertIs(first, second)
        self.assertIs(IPFSDB.get_instance(), first)

    def test_second_construction_keeps_the_data(self):
        db = IPFSDB(self.path, self.raw)
        db.data['QmTqu3Lk3gmTsQVtjU7rYYM37EAW4xNmbuEAp2Mjr4AV7E'] = 'kept'
        IPFSDB(os.path.join(self.dir, 'other.json'), self.raw)  # must not re-run __init__ on the open database
        self.assertEqual(IPFSDB.get_instance().data.get('QmTqu3Lk3gmTsQVtjU7rYYM37EAW4xNmbuEAp2Mjr4AV7E'), 'kept')
        self.assertEqual(IPFSDB.get_instance().path, db.path)

    def test_init_runs_once(self):
        with mock.patch.object(IPFSDB, '_open', autospec=True, side_effect=IPFSDB._open) as opened:
            IPFSDB(self.path, self.raw)
            IPFSDB(self.path, self.raw)
        self.assertEqual(opened.call_count, 1)

    def test_failed_open_leaves_nothing_behind(self):
        with mock.patch('electrum.ipfs_db.test_read_write_permissions', side_effect=IOError('read-only')):
            with self.assertRaises(IPFSDBReadWriteError):
                IPFSDB(self.path, self.raw)
        self.assertFalse(IPFSDB.is_initialized())
        self.assertIsNone(IPFSDB._instance)
        IPFSDB.initialize(self.path, self.raw)  # a later open works
        self.assertTrue(IPFSDB.is_initialized())


class TestRemoveBroadcastWithoutGUI(ElectrumTestCase):
    """remove_broadcast_to_watch used to call IPFSDB.get_instance() unguarded and crash without the GUI."""

    def setUp(self):
        super().setUp()
        IPFSDB._close_for_tests()
        self.dir = tempfile.mkdtemp(prefix='ipfsdb-test-')

    def tearDown(self):
        IPFSDB._close_for_tests()
        shutil.rmtree(self.dir, ignore_errors=True)
        super().tearDown()

    def _adb(self):
        adb = mock.Mock()
        adb.lock = threading.RLock()
        adb.get_broadcasts.return_value = [(b'\x12\x20' + bytes(32), 1, 100, 'aa' * 32, 0),
                                           (b'\x12\x20' + bytes([1]) * 32, 2, 101, 'bb' * 32, 0)]
        return adb

    def test_without_ipfs_db(self):
        adb = self._adb()
        AddressSynchronizer.remove_broadcast_to_watch(adb, 'NFTRVN/GOLD')
        self.assertEqual([c.args for c in adb.db.remove_verified_broadcast.call_args_list],
                         [('NFTRVN/GOLD', 'aa' * 32), ('NFTRVN/GOLD', 'bb' * 32)])
        adb.db.remove_broadcast_to_watch.assert_called_once_with('NFTRVN/GOLD')

    def test_with_ipfs_db(self):
        IPFSDB.initialize(os.path.join(self.dir, 'ipfs.json'), os.path.join(self.dir, 'raw'))
        adb = self._adb()
        with mock.patch.object(IPFSDB, 'dissociate_asset_with_ipfs') as dissociate:
            AddressSynchronizer.remove_broadcast_to_watch(adb, 'NFTRVN/GOLD')
        self.assertEqual(dissociate.call_count, 2)
        dissociate.assert_called_with(b'\x12\x20' + bytes([1]) * 32, 'NFTRVN/GOLD')
        adb.db.remove_broadcast_to_watch.assert_called_once_with('NFTRVN/GOLD')
