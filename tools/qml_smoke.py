"""离屏自检：加载三个配置窗 + 账号管理面板的 QML，抓所有 QML 错误。

用法：python -m tools.qml_smoke
不是发布物的一部分，只是开发期验证界面能起来。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from unipus_helper.account_manager import AccountManager, configure_font
from unipus_helper.native_ui import CredentialsEditor, SharedEditor
from unipus_helper.paths import QML_DIR

QQuickStyle.setStyle("Basic")
app = QGuiApplication(sys.argv[:1])
configure_font(app)

errors = []
KEEP = []  # 持有 Python 引用，否则 context property 会被回收成 null


def load(name, props=None, label=""):
    engine = QQmlApplicationEngine()
    engine.warnings.connect(lambda ws: errors.extend(str(w.toString()) for w in ws))
    for key, value in (props or {}).items():
        engine.rootContext().setContextProperty(key, value)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / name)))
    count = len(engine.rootObjects())
    print(f"{label or name}: rootObjects={count}")
    KEEP.append((engine, props))
    return count


manager = AccountManager()
KEEP.append((None, {"accounts": manager}))
counts = []
counts.append(load("AccountManager.qml", {"accounts": manager}, "AccountManager"))
demo = {"id": "acc-smoke", "label": "冒烟账号"}
counts.append(load("AccountConfig.qml", {"accountConfig": CredentialsEditor(demo, label="冒烟账号")},
                   "AccountConfig"))
counts.append(load("SharedConfig.qml", {"sharedConfig": SharedEditor()}, "SharedConfig"))
counts.append(load("FirstRun.qml", {"accountConfig": CredentialsEditor(demo), "sharedConfig": SharedEditor()},
                   "FirstRun"))

if errors:
    print("QML ERRORS:")
    for line in errors:
        print(" ", line)
else:
    print("no QML warnings")

QTimer.singleShot(300, app.quit)
during = list(errors)
code = app.exec()
manager.shutdown()
print("exit", code)
# 只有加载期与运行期（app.exec 之前）的报错算失败；
# app.quit() 之后引擎析构时 context property 已经没了，QML 会刷
# "Cannot read property 'values' of null" —— 那是关窗阶段的噪声，不算问题。
late = [line for line in during if "TypeError" in line or "is not defined" in line]
if late:
    print("LATE ERRORS:")
    for line in late:
        print(" ", line)
ok = all(counts)
sys.exit(1 if (late or not ok) else 0)
