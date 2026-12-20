"""New wallets get standard seeds; segwit seeds and keys are refused with a message.

This chain has no segwit addresses. A wallet made from an Electrum segwit seed, or from a
ypub/zpub, derives p2wpkh/p2wsh keys whose addresses come out as None, so the wallet ends up
with no addresses at all (and wallet creation died on an assert). These tests pin the
'standard' default on every path that makes a new seed, and a clear error on every path
that would take a segwit seed or key in.
"""
import os

from electrum import bitcoin, constants, keystore, mnemonic, version
from electrum.base_wizard import BaseWizard
from electrum.bip32 import BIP32Node
from electrum.commands import Commands, get_parser, known_commands, command_options
from electrum.mnemonic import Mnemonic, SegwitNotSupported, seed_type
from electrum.simple_config import SimpleConfig
from electrum.util import WalletFileException
from electrum.wallet import create_new_wallet, restore_wallet_from_text, Standard_Wallet
from electrum.wallet_db import WalletDB

from . import ElectrumTestCase


def _seed_with_prefix(prefix: str) -> str:
    """A deterministic Electrum seed of the given version prefix (no make_seed: it refuses segwit)."""
    m = Mnemonic('en')
    i = 1 << 130
    while True:
        i += 1
        s = m.mnemonic_encode(i)
        if mnemonic.is_new_seed(s, prefix) and not mnemonic.is_old_seed(s):
            return s


SEGWIT_SEED = _seed_with_prefix(version.SEED_PREFIX_SW)
STANDARD_SEED = _seed_with_prefix(version.SEED_PREFIX)


def _keys():
    """A segwit (p2wpkh) xpub and xprv, and the standard xpub of the same key, on the current net."""
    node = BIP32Node.from_rootseed(b'\x01' * 32, xtype='p2wpkh')
    return node.to_xpub(), node.to_xprv(), node._replace(xtype='standard').to_xpub()


class _Wizard(BaseWizard):
    """Records what the wizard would show and run, without a GUI."""

    def __init__(self, config):
        self.config = config
        self.errors = []
        self.ran = []
        self.wallet_type = 'standard'
        self.keystores = []
        self.seed_type = None

    def show_error(self, msg):
        self.errors.append(str(msg))

    def run(self, *args):
        self.ran.append(args)

    def show_seed_dialog(self, run_next, seed_text):
        self.ran.append(('show_seed_dialog', self.seed_type))


class TestNoSegwit(ElectrumTestCase):
    TESTNET = True

    def setUp(self):
        super().setUp()
        self.config = SimpleConfig({'electrum_path': self.electrum_path})
        self.wallet_path = os.path.join(self.electrum_path, 'w')

    def test_fixtures(self):
        self.assertEqual('segwit', seed_type(SEGWIT_SEED))
        self.assertEqual('standard', seed_type(STANDARD_SEED))

    def test_make_seed_defaults_to_standard(self):
        for _ in range(3):
            self.assertEqual('standard', seed_type(Mnemonic('en').make_seed()))
        self.assertEqual('standard', seed_type(Mnemonic('en').make_seed(seed_type='standard')))

    def test_make_seed_refuses_segwit(self):
        for t in ('segwit', '2fa_segwit'):
            with self.assertRaises(SegwitNotSupported) as ctx:
                Mnemonic('en').make_seed(seed_type=t)
            self.assertIn(constants.net.LONG_NAME, str(ctx.exception))
            self.assertIn('no segwit addresses', str(ctx.exception))

    async def test_create_new_wallet_has_addresses(self):
        d = create_new_wallet(path=self.wallet_path, config=self.config, gap_limit=2)
        wallet = d['wallet']
        self.assertEqual('standard', seed_type(d['seed']))
        self.assertEqual('standard', wallet.keystore.get_seed_type())
        self.assertEqual('p2pkh', wallet.txin_type)
        addrs = wallet.get_receiving_addresses()
        self.assertEqual(2, len(addrs))
        for addr in addrs:
            self.assertIsInstance(addr, str)
            self.assertTrue(wallet.is_mine(addr))
        # no deterministic lightning key: that needs a segwit seed
        self.assertIsNone(wallet.db.get('lightning_xprv'))

    async def test_create_new_wallet_refuses_segwit(self):
        with self.assertRaises(SegwitNotSupported):
            create_new_wallet(path=self.wallet_path, config=self.config, seed_type='segwit')
        self.assertFalse(os.path.exists(self.wallet_path))

    async def test_command_create_and_make_seed(self):
        cmds = Commands(config=self.config)
        d = await cmds.create(wallet_path=self.wallet_path)
        self.assertEqual('standard', seed_type(d['seed']))
        self.assertEqual(self.wallet_path, d['path'])
        self.assertEqual('standard', seed_type(await cmds.make_seed()))
        with self.assertRaises(SegwitNotSupported):
            await cmds.make_seed(seed_type='segwit')
        with self.assertRaises(SegwitNotSupported):
            await cmds.create(wallet_path=self.wallet_path + '2', seed_type='segwit')

    async def test_command_restore_segwit_seed(self):
        cmds = Commands(config=self.config)
        with self.assertRaises(SegwitNotSupported) as ctx:
            await cmds.restore(SEGWIT_SEED, wallet_path=self.wallet_path)
        self.assertIn('segwit seed', str(ctx.exception))
        self.assertFalse(os.path.exists(self.wallet_path))
        d = await cmds.restore(STANDARD_SEED, wallet_path=self.wallet_path + 's')
        self.assertEqual(self.wallet_path + 's', d['path'])

    async def test_restore_wallet_from_text(self):
        ZPUB, ZPRV, XPUB = _keys()
        for text, what in ((SEGWIT_SEED, 'segwit seed'), (ZPUB, 'segwit master key'),
                           (ZPRV, 'segwit master key')):
            with self.subTest(what=what):
                with self.assertRaises(SegwitNotSupported) as ctx:
                    restore_wallet_from_text(text, path=None, config=self.config)
                self.assertIn(what, str(ctx.exception))
        for text in (STANDARD_SEED, XPUB):
            wallet = restore_wallet_from_text(text, path=None, config=self.config, gap_limit=1)['wallet']
            self.assertEqual('p2pkh', wallet.txin_type)
            self.assertIsInstance(wallet.get_receiving_addresses()[0], str)

    async def test_delete_imported_privkey_address(self):
        """Deleting an imported key's address checks the key's other script types: the segwit ones have
        no address here (None), which used to fail an assert in the wallet db."""
        keys = ' '.join(bitcoin.serialize_privkey(bytes([i]) * 32, True, 'p2pkh') for i in (1, 2))
        wallet = restore_wallet_from_text(keys, path=None, config=self.config)['wallet']
        addr0, addr1 = wallet.get_receiving_addresses()
        wallet.delete_address(addr1)
        self.assertEqual([addr0], wallet.get_receiving_addresses())
        self.assertEqual(1, len(wallet.keystore.keypairs))

    def test_keystore_from_seed(self):
        with self.assertRaises(SegwitNotSupported):
            keystore.from_seed(SEGWIT_SEED, '')
        with self.assertRaises(SegwitNotSupported):
            keystore.from_seed(SEGWIT_SEED, '', True)
        ks = keystore.from_seed(STANDARD_SEED, '')
        self.assertEqual('standard', ks.get_seed_type())
        self.assertTrue(ks.get_master_public_key().startswith('tpub'))

    async def test_open_segwit_wallet_file(self):
        """A wallet file made with a segwit key gives a clear error, not None addresses."""
        ZPUB, _, _ = _keys()
        db = WalletDB('', storage=None, manual_upgrades=False)
        db.put('keystore', keystore.from_xpub(ZPUB).dump())
        db.put('wallet_type', 'standard')
        with self.assertRaises(WalletFileException) as ctx:
            Standard_Wallet(db, config=self.config)
        self.assertIn('no segwit addresses', str(ctx.exception))

    def test_wizard_creates_standard_even_with_nosegwit_off(self):
        for nosegwit in (True, False):
            self.config.WIZARD_DONT_CREATE_SEGWIT = nosegwit
            w = _Wizard(self.config)
            w.choose_seed_type()
            self.assertEqual('standard', w.seed_type)

    def test_wizard_restore_segwit_seed(self):
        w = _Wizard(self.config)
        w.on_restore_seed(SEGWIT_SEED, 'electrum', False)
        self.assertEqual(1, len(w.errors))
        self.assertIn('no segwit addresses', w.errors[0])
        self.assertEqual([('choose_keystore',)], w.ran)
        w = _Wizard(self.config)
        w.on_restore_seed(STANDARD_SEED, 'electrum', False)
        self.assertEqual([], w.errors)
        self.assertEqual('create_keystore', w.ran[0][0])

    def test_wizard_segwit_master_key(self):
        ZPUB, _, XPUB = _keys()
        for wallet_type in ('standard', 'multisig'):
            w = _Wizard(self.config)
            w.wallet_type = wallet_type
            w.on_keystore(keystore.from_xpub(ZPUB))
            self.assertEqual(1, len(w.errors), wallet_type)
            self.assertIn('no segwit addresses', w.errors[0])
            self.assertEqual([], w.keystores)
        w = _Wizard(self.config)
        w.on_keystore(keystore.from_xpub(XPUB))
        self.assertEqual([], w.errors)
        self.assertEqual([('create_wallet',)], w.ran)


class TestCommandLineParser(ElectrumTestCase):

    def test_every_command_option_is_declared(self):
        """get_parser() runs on every start-up (the GUI too): an undeclared option kills it."""
        for name, cmd in known_commands.items():
            for opt in cmd.options:
                if opt in ('wallet', 'wallet_path'):
                    continue  # added by get_parser itself
                self.assertIn(opt, command_options, f'{name}: option {opt!r} has no command_options entry')
        get_parser()
