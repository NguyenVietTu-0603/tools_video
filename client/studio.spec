# -*- mode: python ; coding: utf-8 -*-
import os

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("customtkinter")
pdatas, pbinaries, phidden = collect_all("PIL")
datas += pdatas
binaries += pbinaries
hiddenimports += phidden + ["PIL._tkinter_finder"]
wdatas, wbinaries, whidden = collect_all("webview")
ui_datas = []
for root, _directories, files in os.walk("ui/dist"):
    target = os.path.relpath(root, ".")
    ui_datas.extend(
        (os.path.join(root, filename), target)
        for filename in files
    )
datas += wdatas + ui_datas
binaries += wbinaries
hiddenimports += whidden + [
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="StudioChuoiShot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="StudioChuoiShot",
)
