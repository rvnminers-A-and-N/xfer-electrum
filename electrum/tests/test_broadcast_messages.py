from electrum.network import Network

from . import ElectrumTestCase


class TestAssetBroadcastMessages(ElectrumTestCase):
    """The server passes on the node's reject reason; the wallet turns X Coin's asset reasons into a clear message."""

    def test_asset_to_p2sh_refused_by_1_0_35(self):
        # what xfer-electrumx returns when xcoind 1.0.35 rejects an asset output on a pay-to-script-hash address
        server_msg = ('the transaction was rejected by network rules.\n\n'
                      'bad-txns-op-rvn-asset-not-in-right-script-location (code 16)\n[0200000001...]')
        msg = Network.sanitize_tx_broadcast_response(server_msg)
        self.assertTrue(msg.startswith('bad-txns-op-rvn-asset-not-in-right-script-location\n'))
        self.assertIn('pay-to-script-hash', msg)
        self.assertNotIn('0200000001', msg)  # the server's text (untrusted) is not echoed

    def test_generic_reasons_unchanged(self):
        self.assertEqual(Network.sanitize_tx_broadcast_response('txn-mempool-conflict (code 18)'), 'txn-mempool-conflict')
        self.assertEqual(Network.sanitize_tx_broadcast_response('something new'), 'Unknown error')
