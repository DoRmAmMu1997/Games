# -*- mode: python ; coding: utf-8 -*-

# PyInstaller reads this file to build a single windowed executable. The game
# draws its art and makes its sounds in code, so the window icon is the only
# file to bundle.


a = Analysis(
    ['solitaire.py'],
    pathex=[],
    binaries=[],
    # The window icon is read at runtime through solitaire._resource_path;
    # PyInstaller itself uses the same .ico below for the .exe file icon.
    # audio.py and pygame-ce are found through the imports.
    datas=[('solitaire_icon.ico', '.')],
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
    name='Solitaire Game',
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
    icon=['solitaire_icon.ico'],
)
