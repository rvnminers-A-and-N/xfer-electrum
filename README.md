<p align="center">
  <img src="assets/brand/icon.png" width="128" alt="Xfer Electrum" />
</p>

<h1 align="center">Xfer Electrum</h1>

A lightweight wallet for [X Coin (XFER)](https://github.com/NiftyRaven/x-coin). It connects to an [Xfer ElectrumX server](https://github.com/rvnminers-A-and-N/xfer-electrumx) and defaults to mainnet.

[Getting started](#getting-started) · [Running a server](#running-a-server) · [Creating binaries](#creating-binaries) · [Contributing](#contributing)

## Wallet features

- Send and receive payments with X addresses and `xcoin:` payment URIs.
- Transfer and reissue assets, including sub-assets, unique assets and message channels.
- Select another network with `--testnet` or `--regtest`.

Xfer assigns one root asset per linked X account. Use the node wallet to join the lottery. Xfer has no mining, restricted assets or qualifiers.

```
Licence: MIT Licence
Language: Python (>= 3.8)
BIP44 coin type: 3844
```

## Credit

Built on [Electrum Ravencoin](https://github.com/Electrum-RVN-SIG/electrum-ravencoin)
by kralverde and the Electrum-RVN-SIG, itself built on
[Electrum](https://electrum.org/) by Thomas Voegtlin and the Electrum
developers. Their history is kept in this repository; see AUTHORS and LICENCE.

## Running a server

Xfer ElectrumX: https://github.com/rvnminers-A-and-N/xfer-electrumx (`COIN=Xfer`).

## Servers

This wallet ships with **no default servers** for Xfer main net, test net or regtest
(`DEFAULT_SERVERS = {}` in the `XferMainnet`, `XferTestnet` and `XferRegtest` classes of
`electrum/constants.py`). No public Xfer ElectrumX server is listed yet, so the wallet only
connects to a server you choose:

```
$ xfer-electrum --oneserver --server your.server.example:50002:s
$ xfer-electrum --testnet --oneserver --server your.server.example:51002:s
```

Or open *Tools > Network* in the Qt wallet, untick automatic server selection and
enter the server. The default ports are 50001/50002 (main net), 51001/51002 (test net)
and 50101/50102 (regtest), plain TCP and SSL.

When servers are announced, they go into those `DEFAULT_SERVERS` entries (same format
as Ravencoin's `electrum/servers.json`) in a reviewed change.

## Program name and files

- Program: `xfer-electrum` (from source: `./run_electrum`).
- Wallets and settings: `~/.xfer-electrum` (Linux, macOS), `%APPDATA%\Xfer-Electrum` (Windows);
  `xfer_electrum_data` next to the program in portable mode.
- Icons: made from `assets/brand/icon.png` by `contrib/xfer/make_icons.py`.

## Getting started

Electrum itself is pure Python, and so are most of the required dependencies,
but not everything. The following sections describe how to run from source, but here
is a TL;DR:

```
$ sudo apt-get install libsecp256k1-dev
$ python3 -m pip install --user ".[gui,crypto]"
```

### Not pure-python dependencies

If you want to use the Qt interface, install the Qt dependencies:
```
$ sudo apt-get install python3-pyqt5
```

For elliptic curve operations,
[libsecp256k1](https://github.com/bitcoin-core/secp256k1)
is a required dependency:
```
$ sudo apt-get install libsecp256k1-dev
```

Alternatively, when running from a cloned repository, a script is provided to build
libsecp256k1 yourself:
```
$ sudo apt-get install automake libtool
$ ./contrib/make_libsecp256k1.sh
```

Due to the need for fast symmetric ciphers,
[cryptography](https://github.com/pyca/cryptography) is required.
Install from your package manager (or from pip):
```
$ sudo apt-get install python3-cryptography
```

If you would like hardware wallet support,
[see this](https://github.com/spesmilo/electrum-docs/blob/master/hardware-linux.rst).


### Running from tar.gz

If you downloaded the official package (tar.gz), you can run
Electrum from its root directory without installing it on your
system; all the pure python dependencies are included in the 'packages'
directory. To run Electrum from its root directory, just do:
```
$ ./run_electrum
```

You can also install Electrum on your system, by running this command:
```
$ sudo apt-get install python3-setuptools python3-pip
$ python3 -m pip install --user .
```

This will download and install the Python dependencies used by
Electrum instead of using the 'packages' directory.
It will also place an executable named `electrum` in `~/.local/bin`,
so make sure that is on your `PATH` variable.


### Development version (git clone)

_(For OS-specific instructions, see [here for Windows](contrib/build-wine/README_windows.md),
and [for macOS](contrib/osx/README_macos.md))_

Check out the code from GitHub:
```
$ git clone https://github.com/spesmilo/electrum.git
$ cd electrum
$ git submodule update --init
```

Run install (this should install dependencies):
```
$ python3 -m pip install --user -e .
```

Create translations (optional):
```
$ sudo apt-get install python3-requests gettext qttools5-dev-tools
$ ./contrib/pull_locale
```

Finally, to start Electrum:
```
$ ./run_electrum
```

### Run tests

Run unit tests with `pytest`:
```
$ pytest electrum/tests -v
```

To run a single file, specify it directly like this:
```
$ pytest electrum/tests/test_bitcoin.py -v
```

## Creating Binaries

- [Linux (tarball)](contrib/build-linux/sdist/README.md)
- [Linux (AppImage)](contrib/build-linux/appimage/README.md)
- [macOS](contrib/osx/README.md)
- [Windows](contrib/build-wine/README.md)
- [Android](contrib/android/Readme.md)


## Contributing

Any help testing the software, reporting or fixing bugs, reviewing pull requests
and recent changes, writing tests, or helping with outstanding issues is very welcome.
Implementing new features, or improving/refactoring the codebase, is of course
also welcome, but to avoid wasted effort, especially for larger changes,
we encourage discussing these on the issue tracker or IRC first.

Besides [GitHub](https://github.com/spesmilo/electrum),
most communication about Electrum development happens on IRC, in the
`#electrum` channel on Libera Chat. The easiest way to participate on IRC is
with the web client, [web.libera.chat](https://web.libera.chat/#electrum).
