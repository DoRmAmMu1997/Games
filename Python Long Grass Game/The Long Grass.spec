# -*- mode: python ; coding: utf-8 -*-

# PyInstaller reads this file to build a single windowed executable. The app
# draws its art procedurally. `long_grass_icon.png` (the 256px image from inside
# the .ico) is bundled as the window icon, and `long_grass_icon.ico` gives the
# .exe its file/taskbar icon.


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    # The window icon PNG is read at runtime through main._resource_path; the
    # .ico below is consumed by PyInstaller itself for the .exe file icon.
    datas=[('long_grass_icon.png', '.')],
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
    name='The Long Grass',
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
    icon=['long_grass_icon.ico'],
)
