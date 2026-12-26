#!/usr/bin/env python3
"""Make Xfer Electrum's application icons from the project mark (assets/brand/icon.png).

Writes, in electrum/gui/icons/: electrum.png and electrum_launcher.png (128 px), electrum_presplash.png (512 px),
electrum_dark_icon.png and electrum_light_icon.png (the 32 px tray icon), electrum.ico (16-256 px) and
electrum.icns (16-1024 px). The file names stay Electrum's, so the code and the build scripts find them as before.

Needs PyQt5 (any platform plugin works; use QT_QPA_PLATFORM=offscreen without a display):
    QT_QPA_PLATFORM=offscreen python3 contrib/xfer/make_icons.py
"""

import os
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QGuiApplication, QImage, QImageWriter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SOURCE = os.path.join(ROOT, 'assets', 'brand', 'icon.png')
ICONS = os.path.join(ROOT, 'electrum', 'gui', 'icons')

PNGS = {
    'electrum.png': 128,
    'electrum_launcher.png': 128,
    'electrum_presplash.png': 512,
    'electrum_dark_icon.png': 32,
    'electrum_light_icon.png': 32,
}
ICO_SIZE = 256   # Qt's ICO writer stores one image; Windows scales it down
ICNS_SIZE = 1024


def scaled(image, size):
    return image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def main():
    app = QGuiApplication(sys.argv)  # noqa: F841 (image plugins need an application)
    image = QImage(SOURCE)
    if image.isNull():
        sys.exit('cannot read ' + SOURCE)
    for name, size in PNGS.items():
        if not scaled(image, size).save(os.path.join(ICONS, name), 'PNG'):
            sys.exit('cannot write ' + name)
    for name, fmt, size in (('electrum.ico', b'ico', ICO_SIZE), ('electrum.icns', b'icns', ICNS_SIZE)):
        writer = QImageWriter(os.path.join(ICONS, name), fmt)
        if not writer.write(scaled(image, size)):
            sys.exit('cannot write %s: %s' % (name, writer.errorString()))
    print('wrote', ', '.join(list(PNGS) + ['electrum.ico', 'electrum.icns']))


if __name__ == '__main__':
    main()
