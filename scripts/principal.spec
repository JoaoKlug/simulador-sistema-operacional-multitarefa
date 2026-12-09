# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

RAIZ_PROJETO = Path(SPECPATH).resolve().parent
datas_ctk = collect_data_files('customtkinter')

a = Analysis(
    [str(RAIZ_PROJETO / 'src' / 'principal.py')],
    pathex=[str(RAIZ_PROJETO / 'src')],
    binaries=[],
    datas=datas_ctk,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'unittest',
        'pydoc',
        'doctest',
        'xmlrpc',
        'ftplib',
        'telnetlib',
        'smtplib',
        'sqlite3',
        'multiprocessing',
        'asyncio',
    ],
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
    name='SimuladorSO',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(RAIZ_PROJETO / 'scripts' / 'version_info.txt'),
    icon=str(RAIZ_PROJETO / 'assets' / 'icone_app.ico'),
)
