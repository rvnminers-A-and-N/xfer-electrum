#!/usr/bin/env python3
"""End to end on loopback: xcoind (regtest) -> xfer-electrumx -> this wallet.

    XCOIND=/path/to/xcoind ELECTRUMX=/path/to/xfer-electrumx python3 contrib/xfer/regtest_wallet_e2e.py

xcoind runs with -regtest -listen=0 -connect=0 and RPC on 127.0.0.1, the server
on 127.0.0.1 only, and the wallet in this process (the GUI's Daemon, Network
and Commands, without Qt) talks to that one server. Everything starts and stops
inside this script.

The node claims an identity root with a mock X sign-in, issues a sub-asset with
an IPFS hash and a unique token, and pays an address whose key the wallet
imports. The wallet must then:
  - sync to the node's tip; its XFER and asset balances equal the node's;
  - hold the sub-asset's verified metadata (supply, units, reissuable, IPFS);
  - sign a message the node verifies, and verify one the node signed;
  - send XFER, a sub-asset and the unique token; the node accepts each
    broadcast, and after a block both sides agree on the balances;
  - follow a reorg that drops its asset send and mines it again;
  - read its history, with no traceback in its log.
Exit status 0 when every check passes. Run it with the interpreter that has
both projects' requirements (the server needs plyvel/leveldb).
"""
import asyncio
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from decimal import Decimal

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
sys.path.append(os.path.join(ROOT, 'contrib'))
from regtest_e2e_sync import WalletSync  # noqa: E402  (waits for the node's view, not only the height)
XCOIND = os.environ.get('XCOIND') or sys.exit('set XCOIND to an xcoind binary')
EXDIR = os.environ.get('ELECTRUMX') or sys.exit('set ELECTRUMX to an xfer-electrumx checkout')
RP, EP = int(os.environ.get('RPC_PORT', 28982)), int(os.environ.get('EX_PORT', 50981))
COIN = 10 ** 8
fails, checks = [], 0


def check(cond, what):
    global checks
    checks += 1
    print('ok  ' if cond else 'FAIL', what, flush=True)
    if not cond:
        fails.append(what)


def rpc(method, *params):
    req = urllib.request.Request(f'http://127.0.0.1:{RP}/', json.dumps({'id': 1, 'method': method, 'params': list(params)}).encode(),
                                 {'Authorization': 'Basic ' + base64.b64encode(b'u:p').decode()})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        r = json.load(e)
    if r.get('error'):
        raise RuntimeError(f'{method}{params}: {r["error"]}')
    return r['result']


def wait(fn, what, timeout=180):
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        try:
            last = fn()
            if last:
                return last
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(1)
    raise RuntimeError(f'timed out: {what} ({last!r})')


def node_coin(addr):
    return rpc('getaddressbalance', {'addresses': [addr]})['balance']


def node_assets(addr):
    return {b['assetName']: b['balance'] for b in rpc('getaddressbalance', {'addresses': [addr]}, True)
            if b['assetName'] not in ('XFER', 'RVN') and b['balance']}


W = tempfile.mkdtemp(prefix='xfer-wallet-e2e-')
D, X, WD = (os.path.join(W, n) for n in ('node', 'exdb', 'wallet'))
for p in (D, X, WD):
    os.makedirs(p)
node = subprocess.Popen(['nice', '-n', '19', XCOIND, '-regtest', f'-datadir={D}', '-conf=/dev/null', '-listen=0', '-connect=0',
                         '-dnsseed=0', '-discover=0', '-upnp=0', '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1', f'-rpcport={RP}',
                         '-rpcuser=u', '-rpcpassword=p', '-server=1', '-rest=1', '-txindex=1', '-assetindex=1', '-addressindex=1',
                         '-xoauthmock=NFTRVN:verified', '-printtoconsole=0'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
server = d = loop = None
try:
    wait(lambda: rpc('getblockcount') >= 0, 'node', 60)
    MINER = rpc('getnewaddress')
    mine = lambda n=1: rpc('generatetoaddress', n, MINER)  # noqa: E731
    mine(130)
    rpc('linkxaccount', 'nftrvn')
    mine(1)
    ipfs = 'QmTqu3Lk3gmTsQVtjU7rYYM37EAW4xNmbuEAp2Mjr4AV7E'
    rpc('issue', 'NFTRVN/GOLD', 1000, '', '', 2, True, True, ipfs)
    rpc('issueunique', 'NFTRVN', ['t1'])
    mine(1)
    A1 = rpc('getnewaddress')
    rpc('sendtoaddress', A1, 50)
    rpc('transfer', 'NFTRVN/GOLD', 25, A1)
    rpc('transfer', 'NFTRVN#t1', 1, A1)
    mine(1)
    wif = rpc('dumpprivkey', A1)

    env = dict(os.environ, COIN='Xfer', NET='regtest', DB_DIRECTORY=X, DAEMON_URL=f'http://u:p@127.0.0.1:{RP}/',
               SERVICES=f'tcp://127.0.0.1:{EP}', PEER_DISCOVERY='off', PEER_ANNOUNCE='', ALLOW_ROOT='1')
    exlog = open(os.path.join(W, 'electrumx.log'), 'w')
    server = subprocess.Popen(['nice', '-n', '19', sys.executable, os.path.join(EXDIR, 'electrumx_server')], env=env, cwd=EXDIR,
                              stdout=exlog, stderr=subprocess.STDOUT)
    wait(lambda: 'TCP server listening' in open(exlog.name).read() or server.poll() is not None, 'server listening', 300)
    if server.poll() is not None:
        raise RuntimeError('the server exited: ' + open(exlog.name).read()[-1500:])

    from electrum import constants, util, daemon as edaemon
    from electrum.simple_config import SimpleConfig
    from electrum.commands import Commands
    from electrum.transaction import PartialTxOutput
    from electrum.logging import configure_logging
    constants.select_net(regtest=True)
    check(constants.net.NET_NAME == 'regtest' and constants.net.ADDRTYPE_P2PKH == 140, f'Xfer regtest net ({constants.net.__name__})')
    loop, stop_loop, loop_thread = util.create_and_start_event_loop()
    config = SimpleConfig({'regtest': True, 'electrum_path': WD, 'server': f'127.0.0.1:{EP}:t', 'oneserver': True,
                           'auto_connect': False, 'check_updates': False, 'log_to_file': True})
    configure_logging(config)
    d = edaemon.Daemon(config, listen_jsonrpc=False)
    cmds = Commands(config=config, network=d.network, daemon=d)
    run = lambda coro, t=120: asyncio.run_coroutine_threadsafe(coro, loop).result(t)  # noqa: E731
    wpath = os.path.join(config.path, 'wallets', 'w1')
    os.makedirs(os.path.dirname(wpath), exist_ok=True)
    run(cmds.restore(wif, wallet_path=wpath, encrypt_file=False))
    run(cmds.load_wallet(wallet_path=wpath))
    w = d.get_wallet(wpath)
    check(w.get_addresses() == [A1], f'imported the node address {A1}')

    synced = WalletSync(rpc, wait, w, d.network).caught_up

    def balances():
        # asset name (None for XFER) -> (confirmed, unconfirmed, unmatured)
        bal = w.get_balance(asset_aware=True)
        coin = bal[None][0] if None in bal else 0
        assets = {k: v[0] for k, v in bal.items() if k and v[0]}
        return coin, assets, {k: v[1] for k, v in bal.items() if v[1]}

    def agree(what):
        def same():
            if not synced():
                return None
            coin, assets, unconf = balances()
            return (coin, assets) if (coin == node_coin(A1) and assets == node_assets(A1) and not unconf) else None
        try:
            got = wait(same, what, 180)
            check(True, f'{what}: {got[0] / COIN} XFER, {got[1]}')
        except RuntimeError:
            check(False, f'{what}: wallet {balances()} node {node_coin(A1)} {node_assets(A1)}')

    wait(synced, 'wallet synced')
    print('wallet connected at height', d.network.get_local_height(), flush=True)
    agree('balances equal the node after sync')

    md = wait(lambda: w.adb.get_asset_metadata('NFTRVN/GOLD'), 'NFTRVN/GOLD metadata', 120)
    nd = rpc('getassetdata', 'NFTRVN/GOLD')
    m = md[0]
    check(m.sats_in_circulation == round(nd['amount'] * COIN) and m.divisions == nd['units'] and m.reissuable == bool(nd['reissuable']),
          f'NFTRVN/GOLD metadata: {m.sats_in_circulation} sats, {m.divisions} units, reissuable {m.reissuable}')
    check(m.associated_data_as_ipfs() == ipfs, 'NFTRVN/GOLD IPFS hash')
    from electrum.address_synchronizer import METADATA_VERIFIED
    wait(lambda: w.adb.get_asset_metadata('NFTRVN/GOLD')[1] == METADATA_VERIFIED, 'metadata verified', 120)
    check(True, 'NFTRVN/GOLD metadata verified against its issue transaction')

    # Messages under X Coin's magic both ways
    sig = run(cmds.signmessage(A1, 'xfer e2e', wallet=wpath))
    check(rpc('verifymessage', A1, sig, 'xfer e2e') is True, 'the node verifies the wallet\'s signed message')
    nsig = rpc('signmessage', A1, 'from the node')
    check(run(cmds.verifymessage(A1, nsig, 'from the node')) is True, 'the wallet verifies the node\'s signed message')

    # Sends: coin, sub-asset, unique token
    dest = rpc('getnewaddress')
    sends = []

    def seen(txid):
        # the next send must not spend the same coins: wait until the wallet has this one from the server
        wait(lambda: w.db.get_transaction(txid) is not None and w.is_up_to_date(), f'wallet sees {txid[:16]}', 60)
        return txid
    tx = run(cmds.payto(dest, '3', wallet=wpath))
    sends.append(('3 XFER', seen(run(cmds.broadcast(tx)))))

    def send_asset(asset, sats, to):
        t = w.create_transaction([PartialTxOutput.from_address_and_value(to, sats, asset=asset)], password=None)
        return seen(run(cmds.broadcast(t.serialize())))
    sends.append(('5 NFTRVN/GOLD', send_asset('NFTRVN/GOLD', 5 * COIN, dest)))
    sends.append(('NFTRVN#t1', send_asset('NFTRVN#t1', COIN, dest)))
    for what, txid in sends:
        check(txid in rpc('getrawmempool'), f'the node accepted the wallet\'s send of {what}')
    blk = mine(1)[0]
    check(node_assets(dest) == {'NFTRVN/GOLD': 5 * COIN, 'NFTRVN#t1': COIN} and node_coin(dest) == 3 * COIN,
          f'the receiver holds 3 XFER, 5 NFTRVN/GOLD and NFTRVN#t1 on the node')
    agree('balances equal the node after the sends')

    # A reorg that drops the block with the sends, then mines them again
    rpc('invalidateblock', blk)
    for _, txid in sends:
        rpc('prioritisetransaction', txid, 0, -10 * COIN)
    mine(2)
    check(all(t in rpc('getrawmempool') for _, t in sends), 'node: the sends are back in the mempool after the reorg')
    wait(synced, 'wallet followed the reorg')
    check(all(w.adb.get_tx_height(t).height <= 0 for _, t in sends), 'wallet: the sends are unconfirmed after the reorg')
    for _, txid in sends:
        rpc('prioritisetransaction', txid, 0, 10 * COIN)
    mine(1)
    agree('balances equal the node after the sends are mined again')

    hist = run(cmds.onchain_history(wallet=wpath))
    rows = hist['transactions'] if isinstance(hist, dict) else hist
    # one row per asset a transaction moves, so compare the transaction ids
    got = {r['txid'] for r in rows}
    want = set(rpc('getaddresstxids', {'addresses': [A1]}, True))  # True: asset transactions too
    check(got == want, f'history has every transaction of the address ({len(rows)} rows, {len(got)} transactions, node {len(want)})')
    log = ''
    for root, _, files in os.walk(os.path.join(config.path, 'logs')):
        for f in files:
            log += open(os.path.join(root, f), errors='replace').read()
    bad = [line for line in log.splitlines() if 'Traceback' in line or 'bad asset metadata' in line]
    check(not bad, f'no traceback or metadata failure in the wallet log {bad[:2]}')
except Exception as e:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    print('ERROR', repr(e)[:1500], flush=True)
    fails.append('exception')
finally:
    if d is not None:
        try:
            asyncio.run_coroutine_threadsafe(d.stop(), loop).result(60)
        except Exception as e:  # noqa: BLE001
            print('wallet stop:', repr(e))
            fails.append('wallet did not stop cleanly')
        loop.call_soon_threadsafe(stop_loop.set_result, 1)
    if server:
        server.terminate()  # ElectrumX shuts down cleanly on SIGTERM
        try:
            server.wait(120)
        except subprocess.TimeoutExpired:
            fails.append('server did not stop')
    try:
        rpc('stop')
    except Exception:  # noqa: BLE001
        pass
    try:
        node.wait(120)
    except subprocess.TimeoutExpired:
        fails.append('node did not stop')
    if os.environ.get('KEEP'):
        print('kept', W)
    else:
        shutil.rmtree(W, ignore_errors=True)
print(f'{checks} checks, {len(fails)} failures {fails}', flush=True)
sys.stdout.flush()
os._exit(1 if fails else 0)  # the wallet's threads don't all end on stop
