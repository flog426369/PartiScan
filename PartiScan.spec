# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs
from PyInstaller.utils.hooks import collect_all

datas = [('partiscan/omr/symbols_model.npz', 'partiscan/omr'), ('partiscan/omr/expressions_model.npz', 'partiscan/omr'), ('partiscan/omr/time_digits.npz', 'partiscan/omr'), ('partiscan/omr/key_signs.npz', 'partiscan/omr'), ('partiscan/omr/restore_model.onnx', 'partiscan/omr'), ('partiscan/omr/symbols_net.onnx', 'partiscan/omr'), ('partiscan/gui/icon*.png', 'partiscan/gui'), ('partiscan/manual', 'partiscan/manual')]
binaries = []
hiddenimports = ['PySide6.QtSvg']
binaries += collect_dynamic_libs('onnxruntime')
tmp_ret = collect_all('verovio')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pymupdf')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('rapidocr')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['run_partiscan.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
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
    [],
    exclude_binaries=True,
    name='PartiScan',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='PartiScan',
)
