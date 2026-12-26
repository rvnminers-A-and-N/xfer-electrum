"""Waiting for the wallet in the regtest end-to-end scripts (contrib/xfer, contrib/ravencoin).

The server can send a new tip's header before the scripthash notifications of the same block. For a moment the
wallet is then up to date at the node's height without that block's transactions, and a check that reads the wallet
in that moment sees an old view (no coins yet, or a coin as unspent that the block spent). WalletSync waits for what
the node says the wallet should hold, not only for the height: every transaction of the node's blocks that pays an
address the wallet tracks, or spends such an output, at its mined height.

    sync = WalletSync(rpc, wait, w, d.network)
    sync()              # blocks until caught up; returns the node's height
    sync.caught_up()    # the same test without waiting (for wait(...) loops of the script's own)

rpc(method, *params) calls the node; wait(fn, what, timeout) polls fn until it returns something true, else raises
RuntimeError. The node must answer getblock with verbosity 2 (raw transactions in the block).
"""
from typing import Callable, Dict, List, Set


class WalletSync:
    def __init__(self, rpc: Callable, wait: Callable, wallet, network, timeout: int = 300):
        self.rpc, self.wait, self.w, self.network, self.timeout = rpc, wait, wallet, network, timeout
        self.scanned = 0           # the last node height read
        self.ours = set()          # type: Set[str]  # outpoints "txid:n" that pay an address the wallet tracks
        self.due = {}              # type: Dict[str, int]  # txid -> mined height, of transactions the wallet must hold
        self.why = {}              # type: Dict[str, List[str]]  # txid -> the tracked addresses it pays or spends from
        self.hashes = {}           # type: Dict[int, str]  # height -> block hash read there

    def scan(self) -> int:
        """Read the node's blocks since the last scan; return the node's height."""
        from electrum.transaction import Transaction
        tip = self.rpc('getblockcount')
        # a reorg: forget the blocks the node left (their transactions are due again where they are mined next)
        fork = min(self.scanned, tip)
        while fork > 0 and self.rpc('getblockhash', fork) != self.hashes.get(fork):
            fork -= 1
        if fork < self.scanned:
            for t in [t for t, h in self.due.items() if h > fork]:
                del self.due[t]
            for h in [h for h in self.hashes if h > fork]:
                del self.hashes[h]
            self.scanned = fork
        for h in range(self.scanned + 1, tip + 1):
            self.hashes[h] = self.rpc('getblockhash', h)
            for t in self.rpc('getblock', self.hashes[h], 2)['tx']:
                tx = Transaction(t['hex'])
                hit = ['(spend)' for i in tx.inputs() if i.prevout.to_str() in self.ours]
                for n, o in enumerate(tx.outputs()):
                    if o.address and self.w.adb.is_mine(o.address):
                        self.ours.add(f"{t['txid']}:{n}")
                        hit.append(o.address)
                if hit:
                    self.due[t['txid']] = h
                    self.why[t['txid']] = hit
        self.scanned = tip
        return tip

    def missing(self) -> List[str]:
        return [t for t, h in self.due.items() if self.w.adb.get_tx_height(t).height != h]

    def caught_up(self) -> bool:
        tip = self.scan()
        adb = self.w.adb
        return bool(self.network.is_connected() and self.network.get_local_height() == tip and adb.is_up_to_date()
                    and not adb.get_unverified_txs() and not self.missing())

    def __call__(self, timeout: int = None) -> int:
        try:
            self.wait(self.caught_up, 'the wallet holds what the node says it should', timeout or self.timeout)
        except RuntimeError as e:
            raise RuntimeError(f'{e}: {self.report()}') from None

    def report(self) -> str:
        '''What the wallet, its synchronizer and the server each hold for the missing transactions.'''
        import asyncio
        from electrum.bitcoin import address_to_scripthash
        adb = self.w.adb
        sy = adb.synchronizer

        def server_history(addr):
            try:
                hist = asyncio.run_coroutine_threadsafe(
                    self.network.get_history_for_scripthash(address_to_scripthash(addr)), self.network.asyncio_loop).result(30)
                return [(x['tx_hash'][:12], x['height']) for x in hist][-3:]
            except Exception as e:  # noqa: BLE001
                return repr(e)
        gone = []
        for t in self.missing()[:5]:
            addrs = [a for a in self.why[t] if a != '(spend)']
            gone.append(dict(txid=t, height=self.due[t], wallet_height=adb.get_tx_height(t).height,
                             addresses=[dict(address=a, wallet_history=adb.get_address_history_len(a),
                                             server_history_tail=server_history(a)) for a in addrs] or self.why[t]))
        flags = {k: len(getattr(sy, k)) for k in ('requested_addrs', 'requested_histories', 'requested_tx', '_stale_histories',
                                                   '_handling_addr_statuses', 'rejected_tx', 'held_tx') if hasattr(sy, k)}
        return (f'wallet at {self.network.get_local_height()}, node at {self.scanned}, up to date {adb.is_up_to_date()}, '
                f'synchronizer {flags}, missing {gone}')
        return self.scanned
