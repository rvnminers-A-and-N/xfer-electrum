#!/usr/bin/env python3
"""Regenerate the header vectors in electrum/tests/test_blockchain.py.

    XCOIND=/path/to/xcoind python3 contrib/xfer/make_test_blockchain_vectors.py > vectors.txt

TestBlockchain needs a tree of real X Coin regtest headers (heights in brackets):

    A[0] <- B <- C <- D <- E <- F[5] <- O[6] <- P <- Q <- R <- S <- T <- U[12]
                               F[5] <- G[6] <- H <- I[8] <- J <- K <- L[11]
                                               I[8] <- M[9] <- N <- X <- Y <- Z[13]

A is the regtest genesis. The script starts xcoind (-regtest -listen=0 -connect=0, RPC on 127.0.0.1), mines the main
line, then invalidates O and J in turn to mine the two forks, and prints the raw headers. Each branch pays its own
address, so no fork block repeats one it replaces. Nothing is left running.

It also mines (in Python, no node) one header for TestVerifyHeaderRavencoin. That class keeps the proof-of-work checks
covered on a net that has them: X Coin's own nets do not check proof of work.
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)

XCOIND = os.environ.get('XCOIND') or sys.exit('set XCOIND to an xcoind binary')
RP = int(os.environ.get('RPC_PORT', 28993))


def rpc(method, *params):
    req = urllib.request.Request(f'http://127.0.0.1:{RP}/', json.dumps({'id': 1, 'method': method, 'params': list(params)}).encode(),
                                 {'Authorization': 'Basic ' + base64.b64encode(b'u:p').decode()})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if r.get('error'):
        raise RuntimeError(f'{method}{params}: {r["error"]}')
    return r['result']


def regtest_tree():
    d = tempfile.mkdtemp(prefix='xfer-vectors-')
    node = subprocess.Popen([XCOIND, '-regtest', f'-datadir={d}', '-conf=/dev/null', '-listen=0', '-connect=0', '-dnsseed=0',
                             '-discover=0', '-upnp=0', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1', f'-rpcport={RP}',
                             '-rpcuser=u', '-rpcpassword=p', '-server=1', '-xoauthmock=VECTORS:verified', '-printtoconsole=0'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            try:
                rpc('getblockcount')
                break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        names = {}

        def mine(letters):
            addr = rpc('getnewaddress')
            for letter, h in zip(letters, rpc('generatetoaddress', len(letters), addr)):
                names[letter] = h

        names['A'] = rpc('getblockhash', 0)
        mine('BCDEF')
        mine('OPQRSTU')
        rpc('invalidateblock', names['O'])
        mine('GHIJKL')
        rpc('invalidateblock', names['J'])
        mine('MNXYZ')
        out = {}
        for letter, h in names.items():
            hdr = rpc('getblockheader', h)
            out[letter] = (rpc('getblockheader', h, False), hdr['height'])
        return out
    finally:
        try:
            rpc('stop')
        except Exception:  # noqa: BLE001
            pass
        node.wait(120)
        shutil.rmtree(d, ignore_errors=True)


def ravencoin_pow_header():
    """An X16R header that meets bits 0x1f00ffff (one hash in 65536), and fails it with nonce 42."""
    import x16r_hash
    from electrum import constants
    from electrum.blockchain import Blockchain
    bits = 0x1f00ffff
    target = Blockchain.bits_to_target(bits)
    prev = bytes.fromhex(constants.RavencoinMainnet.GENESIS)[::-1]
    merkle = bytes(range(32))
    ts = 1546300800  # 2019-01-01: X16R era on Ravencoin main net (before X16Rv2 and KAWPOW)

    def raw(nonce):
        return ((4).to_bytes(4, 'little') + prev + merkle + ts.to_bytes(4, 'little') + bits.to_bytes(4, 'little')
                + nonce.to_bytes(4, 'little'))

    def ok(nonce):
        return int.from_bytes(x16r_hash.getPoWHash(raw(nonce)), 'little') <= target
    assert not ok(42)
    nonce = 0
    while not ok(nonce):
        nonce += 1
    return raw(nonce).hex(), constants.RavencoinMainnet.GENESIS, bits


if __name__ == '__main__':
    tree = regtest_tree()
    print('    HEADERS = {')
    for letter in 'ABCDEFOPQRSTUGHIJKLMNXYZ':
        raw, height = tree[letter]
        print(f"        '{letter}': deserialize_header(bfh(\"{raw}\"), {height}),")
    print('    }')
    hdr, prev, bits = ravencoin_pow_header()
    print(f'\n    # TestVerifyHeaderRavencoin\n    valid_header = "{hdr}"\n    prev_hash = "{prev}"\n    bits = {bits:#010x}')
