# -*- coding: utf-8 -*-
#
# Electrum - lightweight Bitcoin client
# Copyright (C) 2018 The Electrum developers
#
# Permission is hereby granted, free of charge, to any person
# obtaining a copy of this software and associated documentation files
# (the "Software"), to deal in the Software without restriction,
# including without limitation the rights to use, copy, modify, merge,
# publish, distribute, sublicense, and/or sell copies of the Software,
# and to permit persons to whom the Software is furnished to do so,
# subject to the following conditions:
#
# The above copyright notice and this permission notice shall be
# included in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
# EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
# NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS
# BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
# ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
# CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import os
import json

from typing import NamedTuple, Union

# Can't import from util due to circular
def inv_dict(d):
    return {v: k for k, v in d.items()}

def read_json(filename, default):
    path = os.path.join(os.path.dirname(__file__), filename)
    try:
        with open(path, 'r') as f:
            r = json.loads(f.read())
    except:
        r = default
    return r


# Xfer Electrum is built on Electrum Ravencoin (Electrum-RVN-SIG, kralverde),
# itself built on Electrum (the Electrum developers).
GIT_REPO_URL = "https://github.com/rvnminers-A-and-N/xfer-electrum"
GIT_REPO_ISSUES_URL = "https://github.com/rvnminers-A-and-N/xfer-electrum/issues"
UPSTREAM_GIT_REPO_URL = "https://github.com/Electrum-RVN-SIG/electrum-ravencoin"
BIP39_WALLET_FORMATS = read_json('bip39_wallet_formats.json', [])


class BurnAmounts(NamedTuple):
    IssueAssetBurnAmount: Union[int, float]
    ReissueAssetBurnAmount: Union[int, float]
    IssueSubAssetBurnAmount: Union[int, float]
    IssueUniqueAssetBurnAmount: Union[int, float]
    IssueMsgChannelAssetBurnAmount: Union[int, float]
    IssueQualifierAssetBurnAmount: Union[int, float]
    IssueSubQualifierAssetBurnAmount: Union[int, float]
    IssueRestrictedAssetBurnAmount: Union[int, float]
    AddNullQualifierTagBurnAmount: Union[int, float]


class BurnAddresses(NamedTuple):
    IssueAssetBurnAddress: str
    ReissueAssetBurnAddress: str
    IssueSubAssetBurnAddress: str
    IssueUniqueAssetBurnAddress: str
    IssueMsgChannelAssetBurnAddress: str
    IssueQualifierAssetBurnAddress: str
    IssueSubQualifierAssetBurnAddress: str
    IssueRestrictedAssetBurnAddress: str
    AddNullQualifierTagBurnAddress: str
    GlobalBurnAddress: str

class AbstractNet:
    GENESIS = None
    CHECKPOINTS = None
    DGW_CHECKPOINTS = None
    DGW_CHECKPOINTS_SPACING = 0
    DGW_CHECKPOINTS_START = 0
    MATURE = 0

    NET_NAME: str
    TESTNET: bool
    WIF_PREFIX: int
    ADDRTYPE_P2PKH: int
    ADDRTYPE_P2SH: int
    SEGWIT_HRP: str
    BOLT11_HRP: str
    GENESIS: str
    BLOCK_HEIGHT_FIRST_LIGHTNING_CHANNELS: int = 0
    BIP44_COIN_TYPE: int
    LN_REALM_BYTE: int
    # The coin the net belongs to, as the data directory names it.
    COIN = 'ravencoin'
    # The unit burns and fees are paid in, as the asset forms show it.
    BURN_UNIT = 'RVN'
    # False on a chain whose blocks carry no proof of work the node checks
    # (Xfer): headers are then checked for their links alone, and every
    # header counts as one unit of work, as the node counts them.
    POW_CHECKED = True
    # Asset types the chain refuses to have issued by a user, by AssetType
    # name (Xfer: roots come only from the protocol; restricted assets and
    # qualifiers are switched off).
    ISSUE_REFUSED = frozenset()
    # Restricted assets, qualifiers, tags and freezes exist on the chain.
    RESTRICTED_ASSETS = True
    # The name the wallet shows for itself.
    APP_NAME = 'Electrum Ravencoin'
    # The payment URI scheme the wallet writes; it reads all of URI_SCHEMES.
    URI_SCHEME = 'raven'
    URI_SCHEMES = ('raven',)
    # The prefix of a signed message, as the node's signmessage hashes it.
    MESSAGE_MAGIC = b'Raven Signed Message:\n'
    # Whether the wallet asks a release feed for newer versions.
    UPDATE_CHECK = True

    @classmethod
    def max_legacy_checkpoint(cls) -> int:
        return max(0, len(cls.CHECKPOINTS) * 2016 - 1)

    @classmethod
    def max_checkpoint(cls) -> int:
        # DGW Checkpoints start at height 400,000 and are every 2016 blocks after
        return max(0, cls.DGW_CHECKPOINTS_START + (len(cls.DGW_CHECKPOINTS) * cls.DGW_CHECKPOINTS_SPACING) - 1)

    @classmethod
    def in_dgw_checkpoint_region(cls, height: int) -> bool:
        '''True inside the DGW checkpoints (headers come in 2016-header chunks there).
        A net without DGW checkpoints has no such region.'''
        return bool(cls.DGW_CHECKPOINTS) and cls.DGW_CHECKPOINTS_START <= height <= cls.max_checkpoint()

    @classmethod
    def rev_genesis_bytes(cls) -> bytes:
        from . import bitcoin
        return bytes.fromhex(bitcoin.rev_hex(cls.GENESIS))


class RavencoinMainnet(AbstractNet):
    NET_NAME = "mainnet"
    TESTNET = False
    WIF_PREFIX = 128
    ADDRTYPE_P2PKH = 60
    ADDRTYPE_P2SH = 122
    ADDRTYPE_P2SH_ALT = 122
    MATURE = 60
    SEGWIT_HRP = "rc"
    BOLT11_HRP = SEGWIT_HRP
    GENESIS = "0000006b444bc2f2ffe627be9d9e7e7a0730000870ef6eb6da46c8eae389df90"
    DEFAULT_PORTS = {'t': '50001', 's': '50002'}
    DEFAULT_SERVERS = read_json('servers.json', {})
    CHECKPOINTS = read_json('checkpoints.json', [])
    DGW_CHECKPOINTS = read_json('checkpoints_dgw.json', [])
    DGW_CHECKPOINTS_SPACING = 2016
    DGW_CHECKPOINTS_START = 168 * DGW_CHECKPOINTS_SPACING  #338_688, DGW starts at 338_778

    X16Rv2ActivationTS = 1569945600
    KawpowActivationTS = 1588788000
    KawpowActivationHeight = 1219736
    nDGWActivationBlock = 338778

    DEFAULT_MESSAGE_CHANNELS = ['ELECTRUM_RAVENCOIN~notification']
    ASSET_PREFIX = b'rvn'
    SHORT_NAME = 'RVN'
    LONG_NAME = 'Ravencoin'

    MULTISIG_ASSETS = False

    XPRV_HEADERS = {
        'standard': 0x0488ade4,  # xprv
        'p2wpkh-p2sh': 0x049d7878,  # yprv
        'p2wsh-p2sh': 0x0295b005,  # Yprv
        'p2wpkh': 0x04b2430c,  # zprv
        'p2wsh': 0x02aa7a99,  # Zprv
    }
    XPRV_HEADERS_INV = inv_dict(XPRV_HEADERS)
    XPUB_HEADERS = {
        'standard': 0x0488b21e,  # xpub
        'p2wpkh-p2sh': 0x049d7cb2,  # ypub
        'p2wsh-p2sh': 0x0295b43f,  # Ypub
        'p2wpkh': 0x04b24746,  # zpub
        'p2wsh': 0x02aa7ed3,  # Zpub
    }
    XPUB_HEADERS_INV = inv_dict(XPUB_HEADERS)
    BIP44_COIN_TYPE = 175

    BURN_AMOUNTS = BurnAmounts(
        IssueAssetBurnAmount=500,
        ReissueAssetBurnAmount=100,
        IssueSubAssetBurnAmount=100,
        IssueUniqueAssetBurnAmount=5,
        IssueMsgChannelAssetBurnAmount=100,
        IssueQualifierAssetBurnAmount=1000,
        IssueSubQualifierAssetBurnAmount=100,
        IssueRestrictedAssetBurnAmount=1500,
        AddNullQualifierTagBurnAmount=0.1
    )

    BURN_ADDRESSES = BurnAddresses(
        IssueAssetBurnAddress='RXissueAssetXXXXXXXXXXXXXXXXXhhZGt',
        ReissueAssetBurnAddress='RXReissueAssetXXXXXXXXXXXXXXVEFAWu',
        IssueSubAssetBurnAddress='RXissueSubAssetXXXXXXXXXXXXXWcwhwL',
        IssueUniqueAssetBurnAddress='RXissueUniqueAssetXXXXXXXXXXWEAe58',
        IssueMsgChannelAssetBurnAddress='RXissueMsgChanneLAssetXXXXXXSjHvAY',
        IssueQualifierAssetBurnAddress='RXissueQuaLifierXXXXXXXXXXXXUgEDbC',
        IssueSubQualifierAssetBurnAddress='RXissueSubQuaLifierXXXXXXXXXVTzvv5',
        IssueRestrictedAssetBurnAddress='RXissueRestrictedXXXXXXXXXXXXzJZ1q',
        AddNullQualifierTagBurnAddress='RXaddTagBurnXXXXXXXXXXXXXXXXZQm5ya',
        GlobalBurnAddress='RXBurnXXXXXXXXXXXXXXXXXXXXXXWUo9FV'
    )


class RavencoinTestnet(AbstractNet):
    NET_NAME = "testnet"
    BIP44_COIN_TYPE = 1
    LN_REALM_BYTE = 0
    LN_DNS_SEEDS = [
    ]
    TESTNET = True
    WIF_PREFIX = 239
    ADDRTYPE_P2PKH = 111
    ADDRTYPE_P2SH = 196
    ADDRTYPE_P2SH_ALT = 196
    MATURE = 60
    SEGWIT_HRP = "tc"
    BOLT11_HRP = SEGWIT_HRP
    GENESIS = "000000ecfc5e6324a079542221d00e10362bdc894d56500c414060eea8a3ad5a"
    DEFAULT_PORTS = {'t': '51001', 's': '51002'}
    DEFAULT_SERVERS = read_json('servers_testnet.json', {})
    CHECKPOINTS = []
    DGW_CHECKPOINTS = read_json('checkpoints_dgw_testnet.json', [])
    DGW_CHECKPOINTS_SPACING = 2016
    DGW_CHECKPOINTS_START = 0

    X16Rv2ActivationTS = 1567533600
    KawpowActivationTS = 1585159200
    KawpowActivationHeight = 231544
    nDGWActivationBlock = 1

    DEFAULT_MESSAGE_CHANNELS = []
    ASSET_PREFIX = b'rvn'
    SHORT_NAME = 'tRVN'
    LONG_NAME = 'Ravencoin'
    MULTISIG_ASSETS = False
    
    XPRV_HEADERS = {
        'standard': 0x04358394,  # tprv
        'p2wpkh-p2sh': 0x044a4e28,  # uprv
        'p2wsh-p2sh': 0x024285b5,  # Uprv
        'p2wpkh': 0x045f18bc,  # vprv
        'p2wsh': 0x02575048,  # Vprv
    }
    XPRV_HEADERS_INV = inv_dict(XPRV_HEADERS)
    XPUB_HEADERS = {
        'standard': 0x043587cf,  # tpub
        'p2wpkh-p2sh': 0x044a5262,  # upub
        'p2wsh-p2sh': 0x024289ef,  # Upub
        'p2wpkh': 0x045f1cf6,  # vpub
        'p2wsh': 0x02575483,  # Vpub
    }
    XPUB_HEADERS_INV = inv_dict(XPUB_HEADERS)

    BURN_AMOUNTS = BurnAmounts(
        IssueAssetBurnAmount=500,
        ReissueAssetBurnAmount=100,
        IssueSubAssetBurnAmount=100,
        IssueUniqueAssetBurnAmount=5,
        IssueMsgChannelAssetBurnAmount=100,
        IssueQualifierAssetBurnAmount=1000,
        IssueSubQualifierAssetBurnAmount=100,
        IssueRestrictedAssetBurnAmount=1500,
        AddNullQualifierTagBurnAmount=0.1
    )

    BURN_ADDRESSES = BurnAddresses(
        IssueAssetBurnAddress='n1issueAssetXXXXXXXXXXXXXXXXWdnemQ',
        ReissueAssetBurnAddress='n1ReissueAssetXXXXXXXXXXXXXXWG9NLd',
        IssueSubAssetBurnAddress='n1issueSubAssetXXXXXXXXXXXXXbNiH6v',
        IssueUniqueAssetBurnAddress='n1issueUniqueAssetXXXXXXXXXXS4695i',
        IssueMsgChannelAssetBurnAddress='n1issueMsgChanneLAssetXXXXXXT2PBdD',
        IssueQualifierAssetBurnAddress='n1issueQuaLifierXXXXXXXXXXXXUysLTj',
        IssueSubQualifierAssetBurnAddress='n1issueSubQuaLifierXXXXXXXXXYffPLh',
        IssueRestrictedAssetBurnAddress='n1issueRestrictedXXXXXXXXXXXXZVT9V',
        AddNullQualifierTagBurnAddress='n1addTagBurnXXXXXXXXXXXXXXXXX5oLMH',
        GlobalBurnAddress='n1BurnXXXXXXXXXXXXXXXXXXXXXXU1qejP'
    )


class XferMainnet(RavencoinMainnet):
    """Xfer (X Coin, XFER): a fork of Ravencoin 4.8.0 with no mining.

    Blocks are made one a minute by the chain's seed node and pay the
    winners of a lottery. The node does not check proof of work (every
    block counts as one unit of work), so neither does the wallet. Headers
    stay 80 bytes: KAWPOW is moved to 2100-01-01 and never used. Assets
    are Ravencoin's, but roots are assigned by the protocol to signed-in
    X accounts (a user's burn-issued root is invalid), and restricted
    assets, qualifiers and tags are switched off.

    Height 0: the node hashes its genesis with X16R although main net's
    genesis time is past the X16RV2 switch; with a zero previous hash both
    algorithms pick BLAKE for every round and give the same hash.
    """
    COIN = 'xfer'
    BURN_UNIT = 'XFER'
    POW_CHECKED = False
    ISSUE_REFUSED = frozenset({'ROOT', 'QUALIFIER', 'SUB_QUALIFIER', 'RESTRICTED'})
    RESTRICTED_ASSETS = False
    APP_NAME = 'Xfer Electrum'
    # The node's own wallet reads xcoin: URIs; xfer: is read too.
    URI_SCHEME = 'xcoin'
    URI_SCHEMES = ('xcoin', 'xfer')
    MESSAGE_MAGIC = b'X Coin Signed Message:\n'
    # No signed release feed yet.
    UPDATE_CHECK = False
    NET_NAME = "mainnet"
    TESTNET = False
    WIF_PREFIX = 204
    ADDRTYPE_P2PKH = 76     # 'X...'
    ADDRTYPE_P2SH = 139     # 'x...'
    ADDRTYPE_P2SH_ALT = 139
    MATURE = 100
    GENESIS = "7c790cdb7a233c020cb71346082709a185eb6577643a327349112d425a712beb"
    DEFAULT_PORTS = {'t': '50001', 's': '50002'}
    DEFAULT_SERVERS = {}
    CHECKPOINTS = []
    DGW_CHECKPOINTS = []
    DGW_CHECKPOINTS_SPACING = 2016
    DGW_CHECKPOINTS_START = 0

    X16Rv2ActivationTS = 1569945600
    KawpowActivationTS = 4102444800  # 2100-01-01: never reached
    KawpowActivationHeight = 2 ** 31 - 1
    nDGWActivationBlock = 1

    DEFAULT_MESSAGE_CHANNELS = []
    SHORT_NAME = 'XFER'
    LONG_NAME = 'Xfer'
    BIP44_COIN_TYPE = 3844  # the project's own choice; not registered in SLIP-44

    BURN_ADDRESSES = BurnAddresses(
        IssueAssetBurnAddress='XissueAssetXXXXXXXXXXXXXXXXXXwTyxt',
        ReissueAssetBurnAddress='XreissueAssetXXXXXXXXXXXXXXXZNfDqa',
        IssueSubAssetBurnAddress='XissueSubAssetXXXXXXXXXXXXXXcHkFpF',
        IssueUniqueAssetBurnAddress='XissueUniqueAssetXXXXXXXXXXXagKZDZ',
        IssueMsgChannelAssetBurnAddress='XissueMsgChanneLAssetXXXXXXXcZDf2U',
        IssueQualifierAssetBurnAddress='XissueQuaLifierXXXXXXXXXXXXXXAQP3h',
        IssueSubQualifierAssetBurnAddress='XissueSubQuaLifierXXXXXXXXXXb8QkLq',
        IssueRestrictedAssetBurnAddress='XissueRestrictedXXXXXXXXXXXXU7kfQh',
        AddNullQualifierTagBurnAddress='XnuLLTagBurnXXXXXXXXXXXXXXXXdbJo3F',
        GlobalBurnAddress='XgLobaLBurnXXXXXXXXXXXXXXXXXZTDEwo'
    )


class XferTestnet(XferMainnet):
    NET_NAME = "testnet"
    TESTNET = True
    WIF_PREFIX = 247
    ADDRTYPE_P2PKH = 140    # 'y...'
    ADDRTYPE_P2SH = 200
    ADDRTYPE_P2SH_ALT = 200
    GENESIS = "f30becee764cae209a8c7f00e0bd2de34b7ef4645d7b776dbd066c8d0600c002"
    DEFAULT_PORTS = {'t': '51001', 's': '51002'}
    X16Rv2ActivationTS = 1567533600
    SHORT_NAME = 'tXFER'
    BIP44_COIN_TYPE = 1
    XPRV_HEADERS = RavencoinTestnet.XPRV_HEADERS
    XPRV_HEADERS_INV = RavencoinTestnet.XPRV_HEADERS_INV
    XPUB_HEADERS = RavencoinTestnet.XPUB_HEADERS
    XPUB_HEADERS_INV = RavencoinTestnet.XPUB_HEADERS_INV

    BURN_ADDRESSES = BurnAddresses(
        IssueAssetBurnAddress='yissueAssetXXXXXXXXXXXXXXXXXa53BzP',
        ReissueAssetBurnAddress='yReissueAssetXXXXXXXXXXXXXXXcgSAHx',
        IssueSubAssetBurnAddress='yissueSubAssetXXXXXXXXXXXXXXXLKrKM',
        IssueUniqueAssetBurnAddress='yissueUniqueAssetXXXXXXXXXXXXYCYqw',
        IssueMsgChannelAssetBurnAddress='yissueMsgChanneLAssetXXXXXXXcMfYPL',
        IssueQualifierAssetBurnAddress='yissueQuaLifierXXXXXXXXXXXXXXszhtz',
        IssueSubQualifierAssetBurnAddress='yissueSubQuaLifierXXXXXXXXXXaJd6nj',
        IssueRestrictedAssetBurnAddress='yissueRestrictedXXXXXXXXXXXXWy4AP5',
        AddNullQualifierTagBurnAddress='yaddTagBurnXXXXXXXXXXXXXXXXXVtnNZw',
        GlobalBurnAddress='ygLobaLBurnXXXXXXXXXXXXXXXXXcrYmcW'
    )


class XferRegtest(XferTestnet):
    """Local regression-test chain: loopback servers only."""
    NET_NAME = "regtest"
    GENESIS = "1dc800dace1cc1222e03ba3c7852f60d379539074bba923599d0458aeba2b2e4"
    DEFAULT_PORTS = {'t': '50101', 's': '50102'}
    X16Rv2ActivationTS = 1569931200
    SHORT_NAME = 'rXFER'


def all_subclasses(cls):
    """Return all (transitive) subclasses of cls."""
    res = set(cls.__subclasses__())
    for sub in res.copy():
        res |= all_subclasses(sub)
    return res

NETS_LIST = tuple(all_subclasses(AbstractNet))

# don't import net directly, import the module instead (so that net is singleton)
# Xfer Electrum runs on Xfer's nets only; the Ravencoin nets stay defined for
# the upstream test vectors (set_mainnet/set_testnet), and the app never picks them.
net = XferMainnet


def set_mainnet():
    '''Ravencoin main net: for the upstream test vectors only.'''
    global net
    net = RavencoinMainnet

def set_testnet():
    '''Ravencoin test net: for the upstream test vectors only.'''
    global net
    net = RavencoinTestnet

def select_net(*, xfer: bool = True, testnet: bool = False, regtest: bool = False):
    '''Pick Xfer's net from the --testnet and --regtest options (main net
    without either). xfer=False is the Ravencoin nets, for tests.'''
    if xfer:
        if regtest:
            set_xfer_regtest()
        elif testnet:
            set_xfer_testnet()
        else:
            set_xfer_mainnet()
    elif testnet:
        set_testnet()
    else:
        set_mainnet()
    return net

def set_xfer_mainnet():
    global net
    net = XferMainnet

def set_xfer_testnet():
    global net
    net = XferTestnet

def set_xfer_regtest():
    global net
    net = XferRegtest
