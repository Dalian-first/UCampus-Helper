# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（单文件版）：UCampus helper。

和 UnipusHelper.spec 的区别只有一个：onefile —— 所有依赖压进同一个 exe，
发给别人只需要给一个文件。

代价（务必知道）：
  * 体积大：torch + whisper + Qt 全在里面，成品约 300–400 MB
  * 启动慢：每次运行都要把 ~500 MB 解压到 %TEMP%\\_MEIxxxx，冷启动 10–30 秒
  * 占磁盘：运行时临时占用一份完整解压量，关掉才释放
  * 更容易被杀软拦（自解压行为）

    .venv\\Scripts\\pyinstaller --noconfirm UnipusHelper-onefile.spec

产物：dist/UCampus-Helper-Single.exe
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve()

datas = [
    # QML 界面 + 图标（paths.py 里 QML_DIR 指向 unipus_helper/qml）
    (str(ROOT / "unipus_helper" / "qml"), "unipus_helper/qml"),
]
# whisper 需要 mel 滤波器等资源文件，否则识别时报找不到
datas += collect_data_files("whisper")

hiddenimports = [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickControls2",
    "PySide6.QtNetwork",
    "shiboken6",
    "unipus_helper.api_probe",
    "unipus_helper.account_manager",
    "unipus_helper.account_store",
    "unipus_helper.config_defaults",
"unipus_helper.promo",
    "unipus_helper.native_ui",
    "unipus_helper.workbench_controller",
    "unipus_helper.task_grading",
    "unipus_helper.course_catalog",
    "unipus_helper.browser",
    "unipus_helper.environment_checker",
    "unipus_helper.audio_recognizer",
]
hiddenimports += collect_submodules("selenium")
hiddenimports += collect_submodules("whisper")

excludes = [
    "tkinter", "matplotlib", "pandas", "scipy", "IPython", "notebook",
    "pytest", "sphinx", "setuptools._distutils.tests",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
]

a = Analysis(
    [str(ROOT / "UnipusAI_Helper.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="UCampus-Helper-Single",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
