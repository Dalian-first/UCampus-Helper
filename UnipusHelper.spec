# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：UCampus helper。

用 onedir 模式：torch 有 513MB，单文件 exe 每次启动都要把整包解到临时目录，
启动会慢到 10 秒以上，还容易被杀软拦。目录版启动快、可增量更新。

    .venv\\Scripts\\pyinstaller --noconfirm UnipusHelper.spec

产物：dist/UCampus-Helper/UCampus-Helper.exe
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
    # PySide6 的 QML 相关模块必须显式声明，否则 QtQuick 不会被收进包里，
    # 运行时表现为 "libshiboken: could not import module 'PySide6.QtQuick'"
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

# 只排除确定用不到的大件。
# 注意：不能排除任何 PySide6 Qt 模块 —— QtQuick.pyd 在导入时会连带拉起
# QtOpenGL / QtOpenGLWidgets 等绑定，少一个就报
# "libshiboken: could not import module 'PySide6.QtQuick'"。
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
    [],
    exclude_binaries=True,
    name="UCampus-Helper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="UCampus-Helper",
)
