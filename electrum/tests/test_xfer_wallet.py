"""Xfer Electrum as a wallet: its name, payment URIs, signed messages, the X
account claim's dummy input, and the Qt screens' text."""
import ast
import asyncio
import os
import re

from electrum import constants, ecc
from electrum.bip21 import create_bip21_uri, parse_bip21_URI, InvalidBitcoinURI
from electrum.bitcoin import hash160_to_p2pkh
from electrum.crypto import sha256d, hash_160
from electrum.payment_identifier import is_uri
from electrum.transaction import Transaction, TxOutpoint, XID_DUMMY_INDEX

from . import ElectrumTestCase

# An X account's claim of its root asset on regtest (handle nftrvn), from a
# 1.0.35 node: one dummy input, the XID1 record, the root and its owner token.
CLAIM_TX = ('0200000001eb9eee8f59bb5f79ae3a3b3ebbfeb167d488ee64b7354ac371a50ead89d732bb3144495800ffffffff'
            '0300000000000000000c6a0a584944316e667472766e00000000000000002876a914909cfdba2c3fbc8a1eae0eb52e'
            'c29354b85a4f4288acc00c72766e6f074e465452564e217500000000000000003276a914909cfdba2c3fbc8a1eae0e'
            'b52ec29354b85a4f4288acc01672766e71064e465452564e00e1f505000000000000007500000000')
CLAIM_TXID = '96bd91685b4e7104f5a7efa08c03f4c2764824bb9551dc249baab9c41fbbf20c'


class XferCase(ElectrumTestCase):
    NET = constants.XferMainnet

    def setUp(self):
        super().setUp()
        self._old_net = constants.net
        constants.net = self.NET

    def tearDown(self):
        constants.net = self._old_net
        super().tearDown()


class TestXferBrand(XferCase):

    def test_names_and_switches(self):
        for net in (constants.XferMainnet, constants.XferTestnet, constants.XferRegtest):
            self.assertEqual('Xfer Electrum', net.APP_NAME)
            self.assertFalse(net.RESTRICTED_ASSETS)
            self.assertFalse(net.UPDATE_CHECK)
        self.assertTrue(constants.RavencoinMainnet.RESTRICTED_ASSETS)
        self.assertIn('xfer-electrum', constants.GIT_REPO_URL)

    def test_qt_text_names_no_other_chain(self):
        '''No string in the Qt screens names Ravencoin or RVN; comments may.'''
        qt = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'gui', 'qt')
        bad = re.compile(r'ravencoin|\bRVN\b|electrum-rvn', re.IGNORECASE)
        found = []
        for root, _dirs, files in os.walk(qt):
            for name in files:
                if not name.endswith('.py'):
                    continue
                path = os.path.join(root, name)
                with open(path, encoding='utf-8') as f:
                    tree = ast.parse(f.read(), path)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and bad.search(node.value):
                        found.append(f'{name}:{node.lineno}: {node.value[:60]!r}')
        self.assertEqual([], found)


class TestXferUris(XferCase):

    def test_written_with_the_nodes_scheme(self):
        address = hash160_to_p2pkh(bytes([0x11]) * 20)
        self.assertTrue(address.startswith('X'))
        uri = create_bip21_uri(address, 150_000_000, 'tea')
        self.assertTrue(uri.startswith('xcoin:' + address), uri)
        self.assertEqual(150_000_000, parse_bip21_URI(uri)['amount'])

    def test_read_with_either_scheme(self):
        address = hash160_to_p2pkh(bytes([0x11]) * 20)
        for scheme in ('xcoin', 'xfer', 'XCOIN'):
            self.assertTrue(is_uri(f'{scheme}:{address}'))
            self.assertEqual(address, parse_bip21_URI(f'{scheme}:{address}?amount=1')['address'])
        self.assertFalse(is_uri(f'raven:{address}'))
        with self.assertRaises(InvalidBitcoinURI):
            parse_bip21_URI(f'raven:{address}')


class TestXferMessages(XferCase):

    def test_magic_is_the_nodes(self):
        self.assertTrue(ecc.msg_magic(b'hi').startswith(b'\x17X Coin Signed Message:\n'))
        self.assertTrue(ecc.msg_magic(b'hi', net=constants.RavencoinMainnet).startswith(b'\x16Raven Signed Message:\n'))

    def test_sign_and_verify(self):
        key = ecc.ECPrivkey(bytes([7]) * 32)
        address = hash160_to_p2pkh(hash_160(key.get_public_key_bytes(compressed=True)))
        sig = key.sign_message(b'xfer', True)
        self.assertTrue(ecc.verify_message_with_address(address, sig, b'xfer'))
        # A signature over Ravencoin's magic is not one over Xfer's.
        rvn_sig = key.sign_message(b'xfer', True, algo=lambda m: sha256d(ecc.msg_magic(m, net=constants.RavencoinMainnet)))
        self.assertFalse(ecc.verify_message_with_address(address, rvn_sig, b'xfer'))


class TestXferIdentityClaim(XferCase):
    NET = constants.XferRegtest

    def test_dummy_input_spends_no_coin(self):
        tx = Transaction(CLAIM_TX)
        self.assertEqual(CLAIM_TXID, tx.txid())
        (txin,) = tx.inputs()
        self.assertEqual(XID_DUMMY_INDEX, txin.prevout.out_idx)
        self.assertTrue(txin.prevout.is_identity_claim())
        self.assertTrue(txin.spends_no_coin())
        self.assertFalse(txin.is_coinbase_input())
        self.assertEqual(0, txin.value_sats())
        self.assertIsNone(txin.asset)
        # Nothing to fetch, so no network is asked.
        self.assertTrue(asyncio.run(txin.add_info_from_network(None, ignore_network_issues=False)))

    def test_other_outpoints_are_not_claims(self):
        self.assertFalse(TxOutpoint(txid=bytes(32), out_idx=XID_DUMMY_INDEX).is_identity_claim())
        self.assertFalse(TxOutpoint(txid=bytes([1]) * 32, out_idx=0).is_identity_claim())
        self.assertTrue(TxOutpoint(txid=bytes([1]) * 32, out_idx=XID_DUMMY_INDEX).is_identity_claim())

    def test_claim_outputs(self):
        tx = Transaction(CLAIM_TX)
        outs = tx.outputs()
        self.assertEqual(bytes.fromhex('6a0a584944316e667472766e'), outs[0].scriptpubkey)
        self.assertEqual('yZW6Dm6LYrYypAtdysik8sMj59THLycMxU', outs[1].address)
        self.assertEqual({'NFTRVN!', 'NFTRVN'}, {o.asset for o in outs[1:]})
