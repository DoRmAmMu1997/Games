# -*- mode: python ; coding: utf-8 -*-

# PyInstaller reads this file to build a single windowed executable. The app
# draws its board, pieces and sounds procedurally. `chess_icon.png` (the 256px
# image from inside the .ico) is bundled as the window icon, and
# `chess_icon.ico` gives the .exe its file/taskbar icon.
#
# If `engines/stockfish.exe` exists (see engines/README.md), it is bundled for
# levels 6-11, together with its GPL licence text and THIRD_PARTY_NOTICES.md.
# Without it the build still works; those levels then use our own engine.

import os

STOCKFISH = os.path.join('engines', 'stockfish.exe')
bundled_engine = [(STOCKFISH, 'engines')] if os.path.exists(STOCKFISH) else []


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=bundled_engine,  # unpacked to <bundle>/engines/, where stockfish.find_stockfish looks
    # The window icon PNG is read at runtime through main._resource_path; the
    # .ico below is consumed by PyInstaller itself for the .exe file icon.
    datas=[
        ('chess_icon.png', '.'),
        ('licenses/Stockfish-COPYING.txt', 'licenses'),
        ('THIRD_PARTY_NOTICES.md', '.'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Chess',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # open as a normal desktop app without a terminal window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['chess_icon.ico'],
)
