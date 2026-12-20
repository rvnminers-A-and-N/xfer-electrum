import shutil
import tempfile
import sys
import os
import json
from decimal import Decimal
import time
from io import StringIO
import asyncio
import unittest

from electrum.storage import WalletStorage
from electrum.wallet_db import FINAL_SEED_VERSION
from electrum.wallet import (Abstract_Wallet, Standard_Wallet, create_new_wallet,
                             restore_wallet_from_text, Imported_Wallet, Wallet)
from electrum.exchange_rate import ExchangeBase, FxThread
from electrum.util import TxMinedInfo, InvalidPassword
from electrum.bitcoin import COIN
from electrum.wallet_db import WalletDB
from electrum.simple_config import SimpleConfig
from electrum import util

from electrum.mnemonic import SegwitNotSupported, seed_type

from . import ElectrumTestCase
from .test_bitcoin import chain_b58, chain_p2pkh_of_p2wpkh

# Upstream's standard Electrum seed and its keys (test_wallet_vertical.test_electrum_seed_standard).
# Its first Bitcoin address is 1NNkttn1YvVGdqBW4PR6zvc3Zx3H5owKRf; here it is the same hash160 with this
# chain's version byte. (Upstream's tests here used a segwit seed, which this chain refuses.)
STANDARD_SEED = 'cycle rocket west magnet parrot shuffle foot correct salt library feed song'
STANDARD_XPRV = 'xprv9s21ZrQH143K32jECVM729vWgGq4mUDJCk1ozqAStTphzQtCTuoFmFafNoG1g55iCnBTXUzz3zWnDb5CVLGiFvmaZjuazHDL8a81cPQ8KL6'
STANDARD_XPUB = 'xpub661MyMwAqRbcFWohJWt7PHsFEJfZAvw9ZxwQoDa4SoMgsDDM1T7WK3u9E4edkC4ugRnZ8E4xDZRpk8Rnts3Nbt97dPwT52CwBdDWroaZf8U'
STANDARD_ADDR0 = '1NNkttn1YvVGdqBW4PR6zvc3Zx3H5owKRf'


class FakeSynchronizer(object):

    def __init__(self, db):
        self.db = db
        self.store = []

    def add(self, address):
        self.store.append(address)


class WalletTestCase(ElectrumTestCase):

    def setUp(self):
        super(WalletTestCase, self).setUp()
        self.config = SimpleConfig({'electrum_path': self.electrum_path})

        self.wallet_path = os.path.join(self.electrum_path, "somewallet")

        self._saved_stdout = sys.stdout
        self._stdout_buffer = StringIO()
        sys.stdout = self._stdout_buffer

    def tearDown(self):
        super(WalletTestCase, self).tearDown()
        # Restore the "real" stdout
        sys.stdout = self._saved_stdout


class TestWalletStorage(WalletTestCase):

    def test_read_dictionary_from_file(self):

        some_dict = {"a":"b", "c":"d"}
        contents = json.dumps(some_dict)
        with open(self.wallet_path, "w") as f:
            contents = f.write(contents)

        storage = WalletStorage(self.wallet_path)
        db = WalletDB(storage.read(), storage=storage, manual_upgrades=True)
        self.assertEqual("b", db.get("a"))
        self.assertEqual("d", db.get("c"))

    def test_write_dictionary_to_file(self):

        storage = WalletStorage(self.wallet_path)
        db = WalletDB('', storage=storage, manual_upgrades=True)

        some_dict = {
            u"a": u"b",
            u"c": u"d",
            u"seed_version": FINAL_SEED_VERSION}

        for key, value in some_dict.items():
            db.put(key, value)
        db.write()

        with open(self.wallet_path, "r") as f:
            contents = f.read()
        d = json.loads(contents)
        for key, value in some_dict.items():
            self.assertEqual(d[key], value)

class FakeExchange(ExchangeBase):
    def __init__(self, rate):
        super().__init__(lambda self: None, lambda self: None)
        self._quotes = {'TEST': rate}
        self._quotes_timestamp = float("inf")  # spot price from the far future never becomes stale :P

class FakeFxThread:
    def __init__(self, exchange):
        self.exchange = exchange
        self.ccy = 'TEST'

    remove_thousands_separator = staticmethod(FxThread.remove_thousands_separator)
    timestamp_rate = FxThread.timestamp_rate
    ccy_amount_str = FxThread.ccy_amount_str
    history_rate = FxThread.history_rate

class FakeADB:
    def get_tx_height(self, txid):
        # because we use a current timestamp, and history is empty,
        # FxThread.history_rate will use spot prices
        return TxMinedInfo(height=10, conf=10, timestamp=int(time.time()), header_hash='def')

class FakeWallet:
    def __init__(self, fiat_value):
        super().__init__()
        self.fiat_value = fiat_value
        self.db = WalletDB("{}", storage=None, manual_upgrades=True)
        self.adb = FakeADB()
        self.db.transactions = self.db.verified_tx = {'abc':'Tx'}

    default_fiat_value = Abstract_Wallet.default_fiat_value
    price_at_timestamp = Abstract_Wallet.price_at_timestamp
    class storage:
        put = lambda self, x: None

txid = 'abc'
ccy = 'TEST'

class TestFiat(ElectrumTestCase):
    def setUp(self):
        super().setUp()
        self.value_sat = COIN
        self.fiat_value = {}
        self.wallet = FakeWallet(fiat_value=self.fiat_value)
        self.fx = FakeFxThread(FakeExchange(Decimal('1000.001')))
        default_fiat = Abstract_Wallet.default_fiat_value(self.wallet, txid, self.fx, self.value_sat)
        self.assertEqual(Decimal('1000.001'), default_fiat)
        # this fork shows two more decimals than the currency's (fractions of a cent: exchange_rate.ccy_amount_str)
        self.assertEqual('1 000.0010', self.fx.ccy_amount_str(default_fiat, add_thousands_sep=True))

    def test_save_fiat_and_reset(self):
        self.assertEqual(False, Abstract_Wallet.set_fiat_value(self.wallet, txid, ccy, '1000.01', self.fx, self.value_sat))
        saved = self.fiat_value[ccy][txid]
        self.assertEqual('1 000.0100', self.fx.ccy_amount_str(Decimal(saved), add_thousands_sep=True))
        self.assertEqual(True,       Abstract_Wallet.set_fiat_value(self.wallet, txid, ccy, '', self.fx, self.value_sat))
        self.assertNotIn(txid, self.fiat_value[ccy])
        # even though we are not setting it to the exact fiat value according to the exchange rate, precision is truncated away
        self.assertEqual(True, Abstract_Wallet.set_fiat_value(self.wallet, txid, ccy, '1 000.00102', self.fx, self.value_sat))

    def test_too_high_precision_value_resets_with_no_saved_value(self):
        self.assertEqual(True, Abstract_Wallet.set_fiat_value(self.wallet, txid, ccy, '1 000.00101', self.fx, self.value_sat))

    def test_empty_resets(self):
        self.assertEqual(True, Abstract_Wallet.set_fiat_value(self.wallet, txid, ccy, '', self.fx, self.value_sat))
        self.assertNotIn(ccy, self.fiat_value)

    def test_save_garbage(self):
        self.assertEqual(False, Abstract_Wallet.set_fiat_value(self.wallet, txid, ccy, 'garbage', self.fx, self.value_sat))
        self.assertNotIn(ccy, self.fiat_value)


class TestSetUpFailureDoesNotHang(unittest.TestCase):
    '''A failing setUp (TestFiat's once did) skips tearDown: the ElectrumTestCase lock must still be released,
    or the next test waits on it for ever. A lock that is still held fails the test after TEST_LOCK_TIMEOUT.'''

    class Broken(ElectrumTestCase):
        def setUp(self):
            super().setUp()
            raise AssertionError('setUp fails')

        def test_x(self):
            pass

    class Next(ElectrumTestCase):
        TEST_LOCK_TIMEOUT = 1

        def test_x(self):
            pass

    def test_lock_released_after_setup_failure(self):
        result = unittest.TestResult()
        self.Broken('test_x').run(result)
        self.Next('test_x').run(result)
        self.assertEqual(2, result.testsRun)
        self.assertEqual(1, len(result.failures) + len(result.errors))
        self.assertIn('setUp fails', (result.failures + result.errors)[0][1])
        self.assertFalse(ElectrumTestCase._test_lock.locked())

    def test_held_lock_times_out(self):
        result = unittest.TestResult()
        self.assertTrue(ElectrumTestCase._test_lock.acquire(timeout=5))
        try:
            self.Next('test_x').run(result)
        finally:
            ElectrumTestCase._test_lock.release()
        self.assertEqual(1, len(result.errors))
        self.assertIn('lock still held', result.errors[0][1])


class TestCreateRestoreWallet(WalletTestCase):

    async def test_create_new_wallet(self):
        passphrase = 'mypassphrase'
        password = 'mypassword'
        encrypt_file = True
        d = create_new_wallet(path=self.wallet_path,
                              passphrase=passphrase,
                              password=password,
                              encrypt_file=encrypt_file,
                              gap_limit=1,
                              config=self.config)
        wallet = d['wallet']  # type: Standard_Wallet

        # a standard seed (this chain has no segwit addresses), so no deterministic lightning key
        self.assertEqual('standard', seed_type(d['seed']))
        self.assertEqual('p2pkh', wallet.txin_type)
        self.assertIsNone(wallet.db.get('lightning_xprv'))

        wallet.check_password(password)
        self.assertEqual(passphrase, wallet.keystore.get_passphrase(password))
        self.assertEqual(d['seed'], wallet.keystore.get_seed(password))
        self.assertEqual(encrypt_file, wallet.storage.is_encrypted())

    async def test_restore_wallet_from_text_mnemonic(self):
        text = STANDARD_SEED
        passphrase = 'mypassphrase'
        password = 'mypassword'
        encrypt_file = True
        d = restore_wallet_from_text(text,
                                     path=self.wallet_path,
                                     passphrase=passphrase,
                                     password=password,
                                     encrypt_file=encrypt_file,
                                     gap_limit=1,
                                     config=self.config)
        wallet = d['wallet']  # type: Standard_Wallet
        self.assertEqual(passphrase, wallet.keystore.get_passphrase(password))
        self.assertEqual(text, wallet.keystore.get_seed(password))
        self.assertEqual(encrypt_file, wallet.storage.is_encrypted())
        # the passphrase changes the keys: the first address is not the passphrase-less one
        self.assertNotEqual(chain_b58(STANDARD_ADDR0), wallet.get_receiving_addresses()[0])
        self.assertEqual('p2pkh', wallet.txin_type)

    async def test_restore_wallet_from_text_no_storage(self):
        text = STANDARD_SEED
        d = restore_wallet_from_text(
            text,
            path=None,
            gap_limit=1,
            config=self.config,
        )
        wallet = d['wallet']  # type: Standard_Wallet
        self.assertEqual(None, wallet.storage)
        self.assertEqual(text, wallet.keystore.get_seed(None))
        self.assertEqual(chain_b58(STANDARD_ADDR0), wallet.get_receiving_addresses()[0])

    async def test_restore_wallet_from_text_xpub(self):
        text = STANDARD_XPUB
        d = restore_wallet_from_text(text, path=self.wallet_path, gap_limit=1, config=self.config)
        wallet = d['wallet']  # type: Standard_Wallet
        self.assertEqual(text, wallet.keystore.get_master_public_key())
        self.assertEqual(chain_b58(STANDARD_ADDR0), wallet.get_receiving_addresses()[0])

    async def test_restore_wallet_from_text_segwit_xpub_is_refused(self):
        text = 'zpub6nydoME6CFdJtMpzHW5BNoPz6i6XbeT9qfz72wsRqGdgGEYeivso6xjfw8cGcCyHwF7BNW4LDuHF35XrZsovBLWMF4qXSjmhTXYiHbWqGLt'
        with self.assertRaises(SegwitNotSupported):
            restore_wallet_from_text(text, path=self.wallet_path, gap_limit=1, config=self.config)
        self.assertFalse(os.path.exists(self.wallet_path))

    async def test_restore_wallet_from_text_xkey_that_is_also_a_valid_electrum_seed_by_chance(self):
        text = 'yprvAJBpuoF4FKpK92ofzQ7ge6VJMtorow3maAGPvPGj38ggr2xd1xCrC9ojUVEf9jhW5L9SPu6fU2U3o64cLrRQ83zaQGNa6YP3ajZS6hHNPXj'
        self.assertTrue(seed_type(text))  # it is also an Electrum seed...
        # ...but is read as a master key first. A yprv is a segwit key, which this chain refuses.
        with self.assertRaises(SegwitNotSupported) as ctx:
            restore_wallet_from_text(text, path=self.wallet_path, gap_limit=1, config=self.config)
        self.assertIn('master key', str(ctx.exception))

    async def test_restore_wallet_from_text_xprv(self):
        text = STANDARD_XPRV
        d = restore_wallet_from_text(text, path=self.wallet_path, gap_limit=1, config=self.config)
        wallet = d['wallet']  # type: Standard_Wallet
        self.assertEqual(text, wallet.keystore.get_master_private_key(password=None))
        self.assertEqual(chain_b58(STANDARD_ADDR0), wallet.get_receiving_addresses()[0])

    async def test_restore_wallet_from_text_addresses(self):
        addr1 = chain_p2pkh_of_p2wpkh('bc1q2ccr34wzep58d4239tl3x3734ttle92a8srmuw')
        addr2 = chain_p2pkh_of_p2wpkh('bc1qnp78h78vp92pwdwq5xvh8eprlga5q8gu66960c')
        text = f'{addr1} {addr2}'
        d = restore_wallet_from_text(text, path=self.wallet_path, config=self.config)
        wallet = d['wallet']  # type: Imported_Wallet
        self.assertEqual(addr1, wallet.get_receiving_addresses()[0])
        self.assertEqual(2, len(wallet.get_receiving_addresses()))
        # also test addr deletion
        wallet.delete_address(addr2)
        self.assertEqual(1, len(wallet.get_receiving_addresses()))

    async def test_restore_wallet_from_text_privkeys(self):
        text = 'p2pkh:L4jkdiXszG26SUYvwwJhzGwg37H2nLhrbip7u6crmgNeJysv5FHL p2pkh:L24GxnN7NNUAfCXA6hFzB1jt59fYAAiFZMcLaJ2ZSawGpM3uqhb1'
        d = restore_wallet_from_text(text, path=self.wallet_path, config=self.config)
        wallet = d['wallet']  # type: Imported_Wallet
        addr0 = wallet.get_receiving_addresses()[0]
        self.assertEqual(chain_p2pkh_of_p2wpkh('bc1q2ccr34wzep58d4239tl3x3734ttle92a8srmuw'), addr0)
        self.assertEqual('p2pkh:L4jkdiXszG26SUYvwwJhzGwg37H2nLhrbip7u6crmgNeJysv5FHL',
                         wallet.export_private_key(addr0, password=None))
        self.assertEqual(2, len(wallet.get_receiving_addresses()))
        # also test addr deletion
        wallet.delete_address(chain_p2pkh_of_p2wpkh('bc1qnp78h78vp92pwdwq5xvh8eprlga5q8gu66960c'))
        self.assertEqual(1, len(wallet.get_receiving_addresses()))


class TestWalletPassword(WalletTestCase):

    async def test_update_password_of_imported_wallet(self):
        # Upstream loads a seed_version 13 wallet file here, which this wallet cannot open; the same
        # keys restored here make the same kind of wallet, unencrypted and without a password.
        wallet = restore_wallet_from_text('L2sED74axVXC4H8szBJ4rQJrkfem7UMc6usLCPUoEWxDCFGUaGUM L3Gi6EQLvYw8gEEUckmqawkevfj9s8hxoQDFveQJGZHTfyWnbk1U 5JyVyXU1LiRXATvRTQvR9Kp8Rx1X84j2x49iGkjSsXipydtByUq', path=self.wallet_path, config=self.config,
                                          encrypt_file=False)['wallet']

        wallet.check_password(None)

        wallet.update_password(None, "1234")

        with self.assertRaises(InvalidPassword):
            wallet.check_password(None)
        with self.assertRaises(InvalidPassword):
            wallet.check_password("wrong password")
        wallet.check_password("1234")

    async def test_update_password_of_standard_wallet(self):
        # Upstream loads a seed_version 13 wallet file here, which this wallet cannot open; the same
        # keys restored here make the same kind of wallet, unencrypted and without a password.
        wallet = restore_wallet_from_text('cereal wise two govern top pet frog nut rule sketch bundle logic', path=self.wallet_path, config=self.config,
                                          encrypt_file=False)['wallet']

        wallet.check_password(None)

        wallet.update_password(None, "1234")
        with self.assertRaises(InvalidPassword):
            wallet.check_password(None)
        with self.assertRaises(InvalidPassword):
            wallet.check_password("wrong password")
        wallet.check_password("1234")

    async def test_update_password_with_app_restarts(self):
        # Upstream loads a seed_version 13 wallet file here, which this wallet cannot open; the same
        # keys restored here make the same kind of wallet, unencrypted and without a password.
        wallet = restore_wallet_from_text('L2sED74axVXC4H8szBJ4rQJrkfem7UMc6usLCPUoEWxDCFGUaGUM L3Gi6EQLvYw8gEEUckmqawkevfj9s8hxoQDFveQJGZHTfyWnbk1U 5JyVyXU1LiRXATvRTQvR9Kp8Rx1X84j2x49iGkjSsXipydtByUq', path=self.wallet_path, config=self.config,
                                          encrypt_file=False)['wallet']
        await wallet.stop()

        storage = WalletStorage(self.wallet_path)
        # if storage.is_encrypted():
        #     storage.decrypt(password)
        db = WalletDB(storage.read(), storage=storage, manual_upgrades=False)
        wallet = Wallet(db, config=self.config)

        wallet.check_password(None)

        wallet.update_password(None, "1234")
        with self.assertRaises(InvalidPassword):
            wallet.check_password(None)
        with self.assertRaises(InvalidPassword):
            wallet.check_password("wrong password")
        wallet.check_password("1234")
