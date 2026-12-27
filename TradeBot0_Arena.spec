# -*- mode: python ; coding: utf-8 -*-
# How the Windows app is packaged. This file is the only place that decides it;
# run build_exe.ps1 rather than calling PyInstaller with extra options.
#
# One-folder build on purpose: a one-file exe unpacks itself to %TEMP% on every
# launch, which cost about 4 seconds. The installer ships the folder instead.
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32 import versioninfo as vi

ROOT = Path(SPECPATH)
APP_VERSION = re.search(r'^APP_VERSION = "V([\d.]+)"', (ROOT / "src/version.py").read_text(encoding="utf-8"), re.M)[1]

datas = [
    ('src/gui/assets', 'src/gui/assets'),
    ('LICENSE', '.'),
    ('PRIVACY.md', '.'),
    ('TERMS.md', '.'),
    ('THIRD_PARTY_LICENSES.md', '.'),
    ('translations', 'translations'),
]
binaries = []
hiddenimports = ['clr']
for package in ('webview', 'clr_loader', 'pythonnet', 'websockets'):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# Development tools and packages that other hooks would otherwise pull in.
excludes = [
    'tkinter', 'unittest', 'pydoc', 'doctest', 'test', 'lib2to3',
    'pytest', '_pytest', 'pygments', 'setuptools', 'pkg_resources', 'pip', 'wheel',
    'PyInstaller', 'pefile', 'playwright', 'greenlet', 'dearpygui',
    'aiohttp', 'pandas', 'yfinance', 'ccxt', 'lxml', 'bs4', 'curl_cffi', 'cryptography', 'coincurve', 'peewee', 'PIL',
    'matplotlib', 'IPython', 'numpy.f2py', 'numpy.testing',
]

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# Shown by Windows before Python has even started.
splash = Splash(
    'src/gui/assets/splash_logo.png',
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    text_size=12,
    minify_script=True,
    always_on_top=True,
)

# File properties: Task Manager and the firewall prompt show these.
numbers = tuple(int(n) for n in APP_VERSION.split('.')) + (0,)
version_info = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        vi.StringFileInfo([vi.StringTable('040904B0', [
            vi.StringStruct('CompanyName', 'will095614'),
            vi.StringStruct('FileDescription', 'TradeBot0'),
            vi.StringStruct('FileVersion', APP_VERSION),
            vi.StringStruct('InternalName', 'TradeBot0_Arena'),
            vi.StringStruct('LegalCopyright', 'Copyright (c) 2026 will095614. MIT License.'),
            vi.StringStruct('OriginalFilename', 'TradeBot0_Arena.exe'),
            vi.StringStruct('ProductName', 'TradeBot0'),
            vi.StringStruct('ProductVersion', APP_VERSION),
        ])]),
        vi.VarFileInfo([vi.VarStruct('Translation', [0x0409, 0x04B0])]),
    ],
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    [],
    exclude_binaries=True,
    name='TradeBot0_Arena',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # packed executables trigger antivirus false positives
    console=False,
    disable_windowed_traceback=False,
    version=version_info,
    icon=['src/gui/assets/app_icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    splash.binaries,
    strip=False,
    upx=False,
    name='TradeBot0_Arena',
)
