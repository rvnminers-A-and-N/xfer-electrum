"""Xfer (X Coin) nets: genesis and header hashing, header checks without proof
of work, prefixes, the assets it refuses to have issued, and net selection."""
import os
import struct
import subprocess
import sys

import x16r_hash
import x16rv2_hash

from electrum import constants, blockchain, util
from electrum.asset import (AssetException, AssetType, generate_create_script, get_asset_type_of_name,
                            get_issue_refusal)
from electrum.bitcoin import (address_to_script, base_decode, b58_address_to_hash160, hash160_to_p2pkh, hash160_to_p2sh,
                              is_address, serialize_privkey, deserialize_privkey)
from electrum.blockchain import Blockchain, InvalidHeader, deserialize_header, hash_header, serialize_header
from electrum.exchange_rate import FxThread
from electrum.simple_config import SimpleConfig
from electrum.util import bfh, make_dir

from . import ElectrumTestCase

MERKLE = 'bacf268e26e66e3c7c3ac634652bc7765c5f6d97c796fe1b288d16b9f0e4b0b5'
XFER_NETS = (constants.XferMainnet, constants.XferTestnet, constants.XferRegtest)
# (net, nVersion, nTime) of each genesis, from the node's chainparams; nonce 1, bits 0x207fffff.
GENESIS = (
    (constants.XferMainnet, 4, 1789197360),
    (constants.XferTestnet, 2, 1537466400),
    (constants.XferRegtest, 4, 1524179366),
)


def raw_header(version: int, prev: bytes, merkle: bytes, ntime: int, bits=0x207fffff, nonce=1) -> bytes:
    return struct.pack('<i', version) + prev + merkle + struct.pack('<III', ntime, bits, nonce)


def genesis_raw(version: int, ntime: int) -> bytes:
    return raw_header(version, bytes(32), bytes.fromhex(MERKLE)[::-1], ntime)


class XferNetCase(ElectrumTestCase):
    NET = constants.XferRegtest

    def setUp(self):
        super().setUp()
        self._old_net = constants.net
        constants.net = self.NET

    def tearDown(self):
        constants.net = self._old_net
        super().tearDown()


class TestXferHeaders(XferNetCase):

    def test_genesis_hash_every_net(self):
        for net, version, ntime in GENESIS:
            constants.net = net
            raw = genesis_raw(version, ntime)
            self.assertEqual(net.GENESIS, hash_header(deserialize_header(raw, 0)))

    def test_genesis_same_under_both_algorithms(self):
        # The node hashes its genesis with X16R though main net's genesis time
        # is past the X16RV2 switch. A zero previous hash picks BLAKE for all
        # sixteen rounds, so both algorithms agree: height 0 needs no special case.
        self.assertGreaterEqual(GENESIS[0][2], constants.XferMainnet.X16Rv2ActivationTS)
        for net, version, ntime in GENESIS:
            raw = genesis_raw(version, ntime)
            self.assertEqual(x16r_hash.getPoWHash(raw), x16rv2_hash.getPoWHash(raw))

    def test_algorithm_by_time(self):
        prev = bytes(range(32))  # an order with Keccak, Luffa and SHA-512, where the two differ
        for net in XFER_NETS:
            constants.net = net
            before = raw_header(0x30000000, prev, bytes(32), net.X16Rv2ActivationTS - 1)
            after = raw_header(0x30000000, prev, bytes(32), net.X16Rv2ActivationTS)
            self.assertNotEqual(x16r_hash.getPoWHash(after), x16rv2_hash.getPoWHash(after))
            self.assertEqual(x16r_hash.getPoWHash(before)[::-1].hex(), hash_header(deserialize_header(before, 5)))
            self.assertEqual(x16rv2_hash.getPoWHash(after)[::-1].hex(), hash_header(deserialize_header(after, 5)))

    def test_headers_stay_80_bytes(self):
        # Past Ravencoin's KAWPOW time the header is still read as 80 bytes and hashed with X16RV2.
        raw = raw_header(0x30000000, bytes(range(32)), bytes(32), constants.RavencoinMainnet.KawpowActivationTS + 1)
        h = deserialize_header(raw, 2_000_000)
        self.assertNotIn('mix_hash', h)
        self.assertEqual(raw.hex(), serialize_header(h)[:160])
        self.assertEqual(x16rv2_hash.getPoWHash(raw)[::-1].hex(), hash_header(h))

    def test_no_dgw_checkpoint_region(self):
        for net in XFER_NETS:
            self.assertFalse(net.in_dgw_checkpoint_region(0))
            self.assertFalse(net.in_dgw_checkpoint_region(2016))
        rvn = constants.RavencoinMainnet
        self.assertTrue(rvn.in_dgw_checkpoint_region(rvn.DGW_CHECKPOINTS_START))
        self.assertFalse(rvn.in_dgw_checkpoint_region(rvn.DGW_CHECKPOINTS_START - 1))


class TestXferChain(XferNetCase):
    NET = constants.XferMainnet  # TESTNET False: the proof-of-work rule alone must skip the checks

    def setUp(self):
        super().setUp()
        make_dir(os.path.join(self.electrum_path, 'forks'))
        self.config = SimpleConfig({'electrum_path': self.electrum_path})
        blockchain.blockchains = {}
        self.chain = Blockchain(config=self.config, forkpoint=0, parent=None,
                                forkpoint_hash=constants.net.GENESIS, prev_hash=None)
        blockchain.blockchains[constants.net.GENESIS] = self.chain
        blockchain.init_headers_file_for_best_chain()
        self.assertEqual(0, constants.net.max_checkpoint())

    def tearDown(self):
        blockchain.blockchains = {}
        super().tearDown()

    def _chain_of(self, n: int, bits=0x1d00ffff) -> bytes:
        '''Genesis and n headers after it, linked, with bits no proof of work meets.'''
        data = genesis_raw(4, GENESIS[0][2])
        prev = bfh(constants.net.GENESIS)[::-1]
        for i in range(n):
            raw = raw_header(0x30000000, prev, bytes([i]) * 32, GENESIS[0][2] + 60 * (i + 1), bits=bits, nonce=0)
            data += raw
            prev = x16rv2_hash.getPoWHash(raw)
        return data

    def test_chunk_from_genesis(self):
        data = self._chain_of(5)
        self.chain.verify_chunk(0, data)  # no DGW chunk-size rule, no bits or work check
        self.chain.save_chunk(0, data)
        self.assertEqual(5, self.chain.height())
        self.assertEqual(constants.net.GENESIS, self.chain.get_hash(0))
        self.assertEqual(x16rv2_hash.getPoWHash(data[400:480])[::-1].hex(), self.chain.get_hash(5))
        self.assertEqual(5, self.chain.get_chainwork())  # one unit a block, as the node counts
        self.assertEqual(0, self.chain.get_target(6))

    def test_chunk_with_a_broken_link(self):
        data = bytearray(self._chain_of(3))
        data[80 * 2 + 4] ^= 1  # header 2's previous hash
        with self.assertRaises(InvalidHeader):
            self.chain.verify_chunk(0, bytes(data))

    def test_can_connect_next_header(self):
        data = self._chain_of(2)
        self.chain.save_chunk(0, data[:160])
        self.assertTrue(self.chain.can_connect(deserialize_header(data[160:240], 2)))
        self.assertFalse(self.chain.can_connect(deserialize_header(data[80:160], 2)))
        self.assertTrue(self.chain.can_connect(deserialize_header(data[:80], 0), check_height=False))
        wrong_genesis = genesis_raw(2, GENESIS[0][2])  # testnet's version on main net's time
        self.assertFalse(self.chain.can_connect(deserialize_header(wrong_genesis, 0), check_height=False))

    def test_verify_header_checks_links_alone(self):
        data = self._chain_of(1, bits=0x03000001)  # a target no hash meets
        h = deserialize_header(data[80:160], 1)
        Blockchain.verify_header(h, constants.net.GENESIS, target=1, expected_header_hash=hash_header(h))
        with self.assertRaises(InvalidHeader):
            Blockchain.verify_header(h, '00' * 32, target=1)
        with self.assertRaises(InvalidHeader):
            Blockchain.verify_header(h, constants.net.GENESIS, target=1, expected_header_hash='11' * 32)

    def test_ravencoin_still_checks_work(self):
        constants.net = constants.RavencoinMainnet
        h = deserialize_header(raw_header(0x30000000, bytes(32), bytes(32), 1500000000, bits=0x1d00ffff, nonce=0), 1)
        with self.assertRaises(InvalidHeader):
            Blockchain.verify_header(h, '00' * 32, target=Blockchain.bits_to_target(0x1d00ffff))


# Genesis and 8 blocks from an Xfer 1.0.35 regtest node (-xoauthmock, no
# peers): (block hash, header). Blocks 1-8 carry 2026 times, so X16RV2.
REGTEST_HEADERS = [
    ('1dc800dace1cc1222e03ba3c7852f60d379539074bba923599d0458aeba2b2e4', '040000000000000000000000000000000000000000000000000000000000000000000000b5b0e4f0b9168d281bfe96c7976d5f5c76c72b6534c63a7c3c6ee6268e26cfbaa621d95affff7f2001000000'),
    ('21831d942a7d1cc639cffe6f2c952492f89d6ca90c4bf984c144980bdca8ccb2', '00000030e4b2a2eb8a45d0993592ba4b073995370df652783cba032e22c11cceda00c81dc3d7c12fb7931c754fa095304176a2b918725c1a4424883ec945d85047f1ba5cb4c4296bffff7f2000000000'),
    ('cf11548a190f185183923f08dd8cc918b2034aee70265282454672bcb1f44d2a', '00000030b2cca8dc0b9844c184f94b0ca96c9df89224952c6ffecf39c61c7d2a941d8321c666790c9b126fbb949d6e9440a289e5f66d075dd65b0a226b943432697c7ceeb5c4296bffff7f2000000000'),
    ('ae618e5989be763ca26732b115c6a4ccbc7251a6fe28e9ef14ccb9ae04facf98', '000000302a4df4b1bc72464582522670ee4a03b218c98cdd083f928351180f198a5411cff848a078a1fdc5325bd2c3b5a9670cd79a9c4987f106c0431087b923fef7cf86b5c4296bffff7f2000000000'),
    ('581d7a60f4546da2fa53c6b20a4254823aa5c7c7698d3092bec813f87a29bb79', '0000003098cffa04aeb9cc14efe928fea65172bccca4c615b13267a23c76be89598e61ae7a3d4c9cbcb3087292f14809f09b4772dc3aada89b2fd3ef68ff51603fca3d00b6c4296bffff7f2000000000'),
    ('7dec5aaf4fecd65c9c25ddac9f8bc1d0c3e9a7972dde8ff85817841ddd4d27cd', '0000003079bb297af813c8be92308d69c7c7a53a8254420ab2c653faa26d54f4607a1d580a12818b1b4a1ceea9e49a56b3b4235696e6b66c1f12e58a8626dc4729ea322cb6c4296bffff7f2000000000'),
    ('740170e2c83df184c9edf0a68f4cd66d08e04eba8dbd5e204118af4f2bdeb38f', '00000030cd274ddd1d841758f88fde2d97a7e9c3d0c18b9facdd259c5cd6ec4faf5aec7de156db78ea44295cf93315703336c944193caabc98dc156c4126cc1fde1e4acfb6c4296bffff7f2000000000'),
    ('3d2a22b5371c998a21421543c59c3ef7d0109ef8b629550d58a2b62958c92488', '000000308fb3de2b4faf1841205ebd8dba4ee0086dd64c8fa6f0edc984f13dc8e27001747c27724879647a18911acc0058160ce7c79c09ce4b795e891e7f48d777f0bb9bb6c4296bffff7f2000000000'),
    ('eef65b760a1fd29a9b8056c988095bf825e48960a163b8b9570d479bba55f916', '000000308824c95829b6a2580d5529b6f89e10d0f73e9cc5431542218a991c37b5222a3d5028ec8c87584d4d5304a14693c6b6120a7d7fe2552ad9d1ad603aebd81e3ffcb7c4296bffff7f2000000000'),
]


class TestXferRegtestNode(XferNetCase):
    NET = constants.XferRegtest

    def test_node_headers_verify_from_genesis(self):
        make_dir(os.path.join(self.electrum_path, 'forks'))
        blockchain.blockchains = {}
        chain = Blockchain(config=SimpleConfig({'electrum_path': self.electrum_path}), forkpoint=0, parent=None,
                           forkpoint_hash=constants.net.GENESIS, prev_hash=None)
        blockchain.blockchains[constants.net.GENESIS] = chain
        blockchain.init_headers_file_for_best_chain()
        blob = b''.join(bfh(raw) for _, raw in REGTEST_HEADERS)
        chain.verify_chunk(0, blob)
        chain.save_chunk(0, blob)
        for height, (block_hash, _) in enumerate(REGTEST_HEADERS):
            self.assertEqual(block_hash, chain.get_hash(height))
        self.assertEqual(8, chain.height())
        blockchain.blockchains = {}


class TestXferKeysAndAddresses(XferNetCase):
    H160 = bytes([0x11]) * 20

    def test_prefixes(self):
        main, test, reg = XFER_NETS
        self.assertTrue(hash160_to_p2pkh(self.H160, net=main).startswith('X'))
        self.assertTrue(hash160_to_p2sh(self.H160, net=main).startswith('x'))
        self.assertTrue(hash160_to_p2pkh(self.H160, net=test).startswith('y'))
        self.assertTrue(hash160_to_p2pkh(self.H160, net=reg).startswith('y'))
        self.assertEqual((76, self.H160), b58_address_to_hash160(hash160_to_p2pkh(self.H160, net=main)))
        self.assertEqual((200, self.H160), b58_address_to_hash160(hash160_to_p2sh(self.H160, net=reg)))
        rvn = hash160_to_p2pkh(self.H160, net=constants.RavencoinMainnet)
        self.assertFalse(is_address(rvn, net=main))
        self.assertTrue(is_address(hash160_to_p2pkh(self.H160, net=main), net=main))
        self.assertEqual('76a914' + self.H160.hex() + '88ac',
                         address_to_script(hash160_to_p2pkh(self.H160, net=main), net=main))

    def test_wif(self):
        secret = bytes(31) + b'\x01'
        for net, prefix in ((constants.XferMainnet, 204), (constants.XferRegtest, 247)):
            constants.net = net
            wif = serialize_privkey(secret, True, 'p2pkh').split(':', 1)[1]
            self.assertEqual(prefix, base_decode(wif, base=58)[0])
            self.assertEqual(('p2pkh', secret, True), deserialize_privkey(wif))

    def test_burn_addresses_are_the_nets_own(self):
        for net in XFER_NETS:
            for address in net.BURN_ADDRESSES:
                self.assertEqual(net.ADDRTYPE_P2PKH, b58_address_to_hash160(address)[0], address)

    def test_coin_types_and_units(self):
        self.assertEqual(3844, constants.XferMainnet.BIP44_COIN_TYPE)
        self.assertEqual(1, constants.XferTestnet.BIP44_COIN_TYPE)
        self.assertEqual(1, constants.XferRegtest.BIP44_COIN_TYPE)
        self.assertEqual(0x0488b21e, constants.XferMainnet.XPUB_HEADERS['standard'])
        self.assertEqual(0x043587cf, constants.XferRegtest.XPUB_HEADERS['standard'])
        constants.net = constants.XferMainnet
        self.assertEqual({'XFER': 8}, util.base_units())
        self.assertEqual('XFER', constants.XferRegtest.BURN_UNIT)
        self.assertEqual('RVN', constants.RavencoinMainnet.BURN_UNIT)
        self.assertEqual({}, constants.XferMainnet.DEFAULT_SERVERS)


class TestXferAssetIssue(XferNetCase):

    def setUp(self):
        super().setUp()
        self.address = hash160_to_p2pkh(bytes([0x22]) * 20)

    def test_types_of_names(self):
        self.assertEqual(AssetType.ROOT, get_asset_type_of_name('ACME'))
        self.assertEqual(AssetType.SUB, get_asset_type_of_name('ACME/TOOLS'))
        self.assertEqual(AssetType.UNIQUE, get_asset_type_of_name('ACME#ONE'))
        self.assertEqual(AssetType.MSG_CHANNEL, get_asset_type_of_name('ACME~NEWS'))
        self.assertEqual(AssetType.OWNER, get_asset_type_of_name('ACME!'))
        self.assertEqual(AssetType.QUALIFIER, get_asset_type_of_name('#KYC'))
        self.assertEqual(AssetType.SUB_QUALIFIER, get_asset_type_of_name('#KYC/#US'))
        self.assertEqual(AssetType.RESTRICTED, get_asset_type_of_name('$ACME'))

    def test_refused_on_xfer(self):
        for name in ('ACME', '#KYC', '#KYC/#US', '$ACME'):
            with self.assertRaises(AssetException, msg=name):
                generate_create_script(self.address, name, 100_000_000, 0, True, None)
        self.assertIn('assigns main assets', get_issue_refusal(AssetType.ROOT))
        self.assertIn('does not have', get_issue_refusal(AssetType.RESTRICTED))
        for name in ('ACME/TOOLS', 'ACME#ONE', 'ACME~NEWS'):
            script = generate_create_script(self.address, name, 100_000_000, 0, False, None)
            self.assertIn(name.encode().hex(), script)
            self.assertIn(b'rvnq'.hex(), script)  # Ravencoin's asset scripts, unchanged

    def test_allowed_on_ravencoin(self):
        constants.net = constants.RavencoinMainnet
        address = hash160_to_p2pkh(bytes([0x22]) * 20)
        for asset_type in AssetType:
            self.assertIsNone(get_issue_refusal(asset_type))
        self.assertTrue(generate_create_script(address, 'ACME', 100_000_000, 0, True, None))


class TestXferSelection(ElectrumTestCase):

    def tearDown(self):
        constants.set_mainnet()
        super().tearDown()

    def test_select_net(self):
        self.assertIs(constants.XferMainnet, constants.select_net())
        self.assertIs(constants.XferTestnet, constants.select_net(testnet=True))
        self.assertIs(constants.XferRegtest, constants.select_net(testnet=True, regtest=True))
        self.assertIs(constants.XferRegtest, constants.select_net(regtest=True))
        # --xfer is kept for old command lines and changes nothing.
        self.assertIs(constants.XferMainnet, constants.select_net(xfer=True))
        # The Ravencoin nets stay for the upstream test vectors only.
        self.assertIs(constants.RavencoinTestnet, constants.select_net(xfer=False, testnet=True))
        self.assertIs(constants.RavencoinMainnet, constants.select_net(xfer=False))
        for net in XFER_NETS:
            self.assertIn(net, constants.NETS_LIST)

    def test_default_net_is_xfer_main_net(self):
        # A fresh interpreter: the tests themselves switch to Ravencoin's vectors.
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        out = subprocess.run([sys.executable, '-c', 'from electrum import constants; print(constants.net.__name__)'],
                             cwd=root, capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual('XferMainnet', out[-1])

    def test_data_directories(self):
        base = self.electrum_path
        for opts, want in (({}, ''),
                           ({'xfer': True}, ''),
                           ({'testnet': True}, 'testnet'),
                           ({'regtest': True}, 'regtest'),
                           ({'testnet': True, 'regtest': True}, 'regtest')):
            config = SimpleConfig(dict(opts, electrum_path=base))
            self.assertEqual(os.path.normpath(os.path.join(base, want)), os.path.normpath(config.path))
        if os.name == 'posix' and 'ANDROID_DATA' not in os.environ:
            self.assertEqual('.xfer-electrum', os.path.basename(util.user_dir()))

    def test_no_ravencoin_explorers_or_prices(self):
        constants.set_xfer_mainnet()
        self.assertEqual({}, util.block_explorer_info())
        config = SimpleConfig({'electrum_path': self.electrum_path, 'use_exchange_rate': True})
        stub = type('Fx', (), {'config': config})()
        self.assertFalse(FxThread.is_enabled(stub))
        constants.set_mainnet()
        self.assertTrue(util.block_explorer_info())
        self.assertEqual(bool(config.FX_USE_EXCHANGE_RATE), FxThread.is_enabled(stub))

    def test_program_is_xfer_electrum(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        script = os.path.join(root, 'electrum', 'xfer_electrum')
        self.assertTrue(os.path.exists(script))
        self.assertFalse(os.path.exists(os.path.join(root, 'electrum', 'electrum_ravencoin')))
        with open(os.path.join(root, 'setup.py')) as f:
            self.assertIn("scripts=['electrum/xfer_electrum']", f.read())
        with open(os.path.join(root, 'xfer-electrum.desktop')) as f:
            desktop = f.read()
        self.assertIn('Exec=xfer_electrum %u', desktop)
        self.assertIn('StartupWMClass=xfer_electrum', desktop)
        self.assertNotIn('electrum_ravencoin', desktop)
        with open(os.path.join(root, 'contrib', 'build-linux', 'appimage', 'apprun.sh')) as f:
            self.assertIn('/usr/bin/xfer_electrum"', f.read())
        with open(os.path.join(root, 'run_electrum')) as f:
            self.assertIn("'xfer_electrum_data'", f.read())
        out = subprocess.run([sys.executable, script, '--help'], capture_output=True, text=True, timeout=120)
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn('xfer_electrum', out.stdout)
