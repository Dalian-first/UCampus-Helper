from __future__ import annotations

import logging
import json
import os
import signal
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QObject, Property,
                            QTimer, Qt, QUrl, Signal, Slot, QtMsgType, qInstallMessageHandler)
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from shiboken6 import delete as delete_qt_object

from .account_store import (CREDENTIAL_KEYS, DEFAULT_CONFIG, SHARED_KEYS, clean_text,
                            load_credentials, load_shared_config,
                            save_credentials, save_shared_config)
from .paths import PROJECT_ROOT, QML_DIR
from .task_grading import score_text
from .workbench_controller import WorkbenchController


def load_config(path):
    if os.path.exists(path):
        # utf-8-sig 同时兼容带 BOM 与不带 BOM（记事本存过的文件常带 BOM）
        with open(path, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
        merged = dict(DEFAULT_CONFIG)
        merged.update(cfg)
        return merged
    return dict(DEFAULT_CONFIG)


def _argv_value(flag):
    """取命令行开关后面跟着的值；缺值返回 None。"""
    if flag in sys.argv:
        index = sys.argv.index(flag)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return None


def account_log_dir():
    """多账号模式下每个账号有独立的日志目录，避免互相覆盖。"""
    override = _argv_value("--log-dir")
    return Path(os.path.abspath(override)) if override else PROJECT_ROOT / "logs"


def save_config(path, data: dict):
    out = dict(data)
    token = out.get("token_full", "")
    if token and isinstance(token, str):
        token = token.strip()
        if (token.startswith("'") and token.endswith("'")) or (
            token.startswith('"') and token.endswith('"')
        ):
            token = token[1:-1].strip()
        out["token_full"] = token

    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    return True


class ConfigEditor(QObject):
    saved = Signal(str, bool)

    def __init__(self, path, first_run=False, label="", close_on_save=False):
        super().__init__()
        self.path = path
        self.first_run = first_run
        self.label = label
        self.close_on_save = close_on_save
        self.completed = False
        self.cfg = load_config(path)

    @Property("QVariantMap", constant=True)
    def values(self):
        return self.cfg

    @Property(bool, constant=True)
    def firstRun(self):
        return self.first_run

    @Property(bool, constant=True)
    def closeOnSave(self):
        return self.close_on_save

    @Property(str, constant=True)
    def accountLabel(self):
        return self.label

    @Slot("QVariantMap")
    def save(self, values):
        data = dict(self.cfg)
        data.update(values)
        for key in DEFAULT_CONFIG:
            if key in ("debug_mode", "screenshot"):
                continue
            if key in data:
                data[key] = clean_text(data[key])
        missing = [label for key, label in (("username", "账号"), ("password", "密码"), ("api_key", "API Key"), ("base_url", "API 地址"), ("model", "模型名称")) if not data.get(key)]
        if missing:
            self.saved.emit("请填写必填项：" + "、".join(missing), False)
            return
        data["debug_mode"] = bool(data.get("debug_mode", False))
        data["screenshot"] = bool(data.get("screenshot", False))
        try:
            data["max_tokens"] = int(data["max_tokens"])
        except (ValueError, TypeError):
            data["max_tokens"] = 32768
        try:
            data["temperature"] = float(data["temperature"])
        except (ValueError, TypeError):
            data["temperature"] = 0.3
        for key, label in (("record_score_threshold", "录音、朗读达标分"),
                           ("score_threshold", "其余题型达标分")):
            try:
                data[key] = float(data[key])
                if not 0 <= data[key] <= 100:
                    raise ValueError
            except (ValueError, TypeError):
                self.saved.emit(f"{label}必须是 0–100 之间的分数", False)
                return
        try:
            # 走账号库保存，保证和老的单账号窗口不会写出两套配置：
            # 登录字段进 login.json，其余进 shared.json，最后物化回这个 config.json。
            self._save_via_store(data)
        except Exception as exc:
            self.saved.emit(f"保存失败：{exc}", False)
            return
        self.cfg = data
        self.completed = True
        self.saved.emit("配置已保存" if self.first_run else "配置已保存，重新启动后生效", True)

    def _save_via_store(self, data: dict) -> None:
        """把一份完整配置拆到账号库：登录字段进 login.json，其余进 shared.json。"""
        from .account_store import save_credentials, save_shared_config
        account = _account_for_config(Path(self.path))
        save_shared_config(data)
        save_credentials(account,
                         {key: data.get(key, "") for key in CREDENTIAL_KEYS},
                         target=Path(self.path))


class CredentialsEditor(QObject):
    """单个账号的登录信息：账号、密码、可选 Token。

    模型 / 接口 / 阈值等设置不在这里——那些是公共配置，所有账号共用一份。
    """

    saved = Signal(str, bool)

    def __init__(self, account: dict, label: str = "", first_run: bool = False,
                 target=None):
        super().__init__()
        self.account = account
        self.label = (label or account.get("label") or "").strip()
        self.first_run = first_run
        self.completed = False
        self.target = target
        self.cfg = load_credentials(account)

    @Property("QVariantMap", constant=True)
    def values(self):
        return self.cfg

    @Property(bool, constant=True)
    def firstRun(self):
        return self.first_run

    @Property(str, constant=True)
    def accountLabel(self):
        return self.label

    @Slot("QVariantMap")
    def save(self, values):
        data = dict(self.cfg)
        data.update(values or {})
        data = {key: clean_text(data.get(key)) for key in CREDENTIAL_KEYS}
        token = data.get("token_full", "")
        if token and ((token.startswith("'") and token.endswith("'"))
                      or (token.startswith('"') and token.endswith('"'))):
            data["token_full"] = token[1:-1].strip()
        missing = [name for key, name in (("username", "账号"), ("password", "密码"))
                   if not data.get(key)]
        if missing and not data.get("token_full"):
            self.saved.emit("请填写：" + "、".join(missing) + "（或填写 Token）", False)
            return
        try:
            save_credentials(self.account, data, target=self.target)
        except Exception as exc:
            self.saved.emit(f"保存失败：{exc}", False)
            return
        self.cfg = data
        self.completed = True
        self.saved.emit("登录信息已保存", True)


class SharedEditor(QObject):
    """公共配置：模型、接口、阈值、浏览器、TTS……所有账号共用一份。"""

    saved = Signal(str, bool)

    def __init__(self):
        super().__init__()
        self.completed = False
        self.cfg = load_shared_config()

    @Property("QVariantMap", constant=True)
    def values(self):
        return self.cfg

    @Slot(str, str, str, result="QVariantMap")
    def testConnection(self, api_key, base_url, model):
        """保存前先试一次，把服务端原话直接给用户看。"""
        from . import api_probe
        return api_probe.probe(clean_text(base_url), clean_text(api_key), clean_text(model))

    @Slot("QVariantMap")
    def save(self, values):
        data = dict(self.cfg)
        data.update(values or {})
        for key in SHARED_KEYS:
            if key in ("debug_mode", "screenshot"):
                continue
            if key in data:
                data[key] = clean_text(data[key])
        missing = [name for key, name in (("api_key", "API Key"), ("base_url", "API 地址"),
                                          ("model", "模型名称")) if not data.get(key)]
        if missing:
            self.saved.emit("请填写必填项：" + "、".join(missing), False)
            return
        data["debug_mode"] = bool(data.get("debug_mode", False))
        data["screenshot"] = bool(data.get("screenshot", False))
        try:
            data["max_tokens"] = int(data["max_tokens"])
        except (ValueError, TypeError):
            data["max_tokens"] = 32768
        try:
            data["temperature"] = float(data["temperature"])
        except (ValueError, TypeError):
            data["temperature"] = 0.3
        for key, name in (("record_score_threshold", "录音、朗读达标分"),
                          ("score_threshold", "其余题型达标分")):
            try:
                score = float(data[key])
                if not 0 <= score <= 100:
                    raise ValueError
            except (ValueError, TypeError):
                self.saved.emit(f"{name}必须是 0–100 之间的分数", False)
                return
            # 整数就写回整数，别在 config.json 里留 60.0
            data[key] = int(score) if score == int(score) else score
        try:
            save_shared_config(data)
        except Exception as exc:
            self.saved.emit(f"保存失败：{exc}", False)
            return
        self.cfg = load_shared_config()
        self.completed = True
        self.saved.emit("公共配置已保存，对全部账号生效", True)


class _ConfigEditorWindow(QObject):
    """管理面板里弹出的配置窗（账号登录信息 / 公共配置）。

    QML 的 ApplicationWindow 自己会创建原生窗口，这里只负责让它活着
    直到用户保存或关闭——对象一旦被回收窗口就没了。
    """

    def __init__(self, qml_name: str, props: dict, parent=None):
        super().__init__(parent)
        # 必须自己存一份：context 属性只持有弱引用，
        # Python 侧一放手，QObject 就被回收，QML 里读到的全是 null。
        self._props = props
        self.engine = QQmlApplicationEngine()
        for key, value in props.items():
            self.engine.rootContext().setContextProperty(key, value)
        self.engine.load(QUrl.fromLocalFile(str(QML_DIR / qml_name)))
        if not self.engine.rootObjects():
            raise RuntimeError(f"配置界面加载失败：{qml_name}")
        self._window = self.engine.rootObjects()[0]
        self._window.editorClosing.connect(self._release)

    def editor(self, key: str):
        """拿到窗内的编辑器对象（给调用方接 saved 信号用）。"""
        return self._props.get(key)

    def _release(self):
        # 不能在窗口自己的 closing 信号里直接销毁 engine —— 那时 QML 还在
        # 这条信号链上跑，销毁会让整个进程带着面板一起崩。排到事件循环下一轮。
        QTimer.singleShot(0, self._do_release)

    def _do_release(self):
        if self.engine is None:
            return
        engine = self.engine
        self.engine = None
        self._window = None
        try:
            _OPEN_EDITORS.remove(self)
        except ValueError:
            pass
        try:
            delete_qt_object(engine)
        except RuntimeError:
            pass


_OPEN_EDITORS = []


def open_account_config(account: dict, label: str = ""):
    """打开某个账号的登录信息窗（由管理面板调用）。"""
    holder = _ConfigEditorWindow(
        "AccountConfig.qml",
        {"accountConfig": CredentialsEditor(account, label=label)})
    _OPEN_EDITORS.append(holder)
    return holder


def open_shared_config():
    """打开公共配置窗（所有账号共用）。"""
    holder = _ConfigEditorWindow("SharedConfig.qml", {"sharedConfig": SharedEditor()})
    _OPEN_EDITORS.append(holder)
    return holder


def open_config_editor(path, label=""):
    """兼容老接口：按 config.json 路径打开完整表单窗。"""
    holder = _ConfigEditorWindow(
        "ConfigEditor.qml",
        {"configEditor": ConfigEditor(path, first_run=False, label=label, close_on_save=True)})
    _OPEN_EDITORS.append(holder)
    return holder


def setup_first_run(path=None):
    """首次配置窗：登录信息 + 公共配置一次填完。

    path 传账号 config.json 路径时，登录信息落到同目录的 login.json，
    公共配置落到 accounts/shared.json —— 两者保存后都会同步物化回这个 config.json，
    所以调用方仍然只看 path 这一个文件。
    """
    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    configure_ui_font(app)
    config_file = Path(path) if path else (PROJECT_ROOT / "config.json")
    account = _account_for_config(config_file)
    editor = CredentialsEditor(account, first_run=True, target=config_file)
    shared = SharedEditor()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("accountConfig", editor)
    engine.rootContext().setContextProperty("sharedConfig", shared)
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "FirstRun.qml")))
    if not engine.rootObjects():
        raise RuntimeError("配置界面加载失败")
    app.exec()
    delete_qt_object(engine)
    return app, (editor.completed and shared.completed)


def _account_for_config(config_file: Path) -> dict:
    """按 config.json 路径找回它属于哪个账号；老式根目录配置固定落到「默认账号」。"""
    from . import account_store
    parent = Path(config_file).parent
    for account in account_store.load_accounts():
        if parent == account_store.account_dir(account["id"]):
            return account
    if parent.resolve() == Path(PROJECT_ROOT).resolve():
        return account_store.ensure_account(account_store.LEGACY_ACCOUNT_ID,
                                            account_store.LEGACY_LABEL)
    return account_store.ensure_account(parent.name, parent.name)


def configure_ui_font(app):
    families = set(QFontDatabase.families())
    preferred = (("Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", "Source Han Sans SC")
                 if sys.platform == "win32" else
                 ("PingFang SC", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei UI"))
    family = next((name for name in preferred if name in families), app.font().family())
    font = QFont(family, 10, QFont.Weight.Medium)
    font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(font)
    return family


class TaskListModel(QAbstractListModel):
    fields = ("taskId", "title", "isRequired", "status", "chosen", "scored", "statusName",
              "sectionHeader", "selectable", "scoreText", "scoreAbnormal")
    roles = {Qt.UserRole + i + 1: name.encode() for i, name in enumerate(fields)}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def roleNames(self):
        return self.roles

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        name = self.roles.get(role)
        return self.rows[index.row()].get(name.decode()) if name else None

    def update(self, rows):
        if self.rows and not rows:
            self.beginRemoveRows(QModelIndex(), 0, len(self.rows) - 1)
            self.rows = []
            self.endRemoveRows()
            return
        if rows and not self.rows:
            self.beginInsertRows(QModelIndex(), 0, len(rows) - 1)
            self.rows = rows
            self.endInsertRows()
            return
        if [r["taskId"] for r in rows] != [r["taskId"] for r in self.rows]:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()
            return
        for i, row in enumerate(rows):
            previous = self.rows[i]
            roles = [role for role, name in self.roles.items()
                     if previous.get(name.decode()) != row.get(name.decode())]
            if roles:
                self.rows[i] = row
                self.dataChanged.emit(self.index(i), self.index(i), roles)


def task_section_label(section, title):
    parts = []
    for part in section.split("/"):
        part = part.strip()
        if part and (not parts or part.casefold() != parts[-1].casefold()):
            parts.append(part)
    if parts and parts[-1].casefold() == title.strip().casefold():
        parts.pop()
    return " / ".join(parts)


class NativeBridge(QObject):
    changed = Signal()
    unitsChanged = Signal()
    noticeChanged = Signal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self._state = {}
        self._units = []
        self._summary = {}
        self._unit = "all"
        self._filter = "all"
        self._query = ""
        self._notice = ""
        self.task_model = TaskListModel(self)
        self.refresh()
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    @Property("QVariantMap", notify=changed)
    def state(self):
        return self._state

    @Property("QVariantList", notify=unitsChanged)
    def units(self):
        return self._units

    @Property("QVariantMap", notify=changed)
    def summary(self):
        return self._summary

    @Property(str, notify=changed)
    def activeUnit(self):
        return self._unit

    @Property(str, notify=changed)
    def activeFilter(self):
        return self._filter

    @Property(str, notify=noticeChanged)
    def notice(self):
        return self._notice

    def _result(self, result):
        if not result.get("ok"):
            self._notice = result.get("error", "操作未完成，请重试")
            self.noticeChanged.emit()
        self.refresh(force=True)

    @Slot()
    def dismissNotice(self):
        self._notice = ""
        self.noticeChanged.emit()

    @Slot()
    def resetFilters(self):
        self._filter = "all"
        self._query = ""
        self.refresh(force=True)

    @Slot(str)
    def chooseUnit(self, unit):
        self._unit = unit
        self.refresh(force=True)

    @Slot(str)
    def chooseFilter(self, value):
        self._filter = value
        self.refresh(force=True)

    @Slot(str)
    def search(self, query):
        self._query = query.casefold().strip()
        self.refresh(force=True)

    @Slot(str, bool)
    def selectTask(self, task_id, chosen):
        self._result(self.controller.set_selection([task_id], chosen))

    @Slot(str)
    def selectVisible(self, mode):
        self._result(self.controller.select_tasks(mode, [r["taskId"] for r in self.task_model.rows]))

    @Slot()
    def toggleVisible(self):
        rows = [r for r in self.task_model.rows if r["selectable"]]
        self._result(self.controller.set_selection(
            [r["taskId"] for r in rows], not (rows and all(r["chosen"] for r in rows))))

    @Slot()
    def clearSelection(self):
        self._result(self.controller.select_tasks("none", [t["id"] for t in self._state["tasks"]]))

    @Slot(bool)
    def excludeUngraded(self, value):
        self._result(self.controller.set_exclude_ungraded(value))

    @Slot(str, result=bool)
    def start(self, action):
        result = self.controller.start_action(action)
        self._result(result)
        return bool(result.get("ok"))

    @Slot()
    def stop(self):
        self._result(self.controller.stop())

    @Slot()
    def restartBrowser(self):
        self._result(self.controller.restart_browser())

    @Slot()
    def copyLogs(self):
        QGuiApplication.clipboard().setText("\n".join(
            f'{row["time"]}  {row["message"]}' for row in self._state["logs"]))
        self._notice = "运行日志已复制"
        self.noticeChanged.emit()

    @Slot()
    def refresh(self, force=False):
        state = self.controller.snapshot()
        if not force and state == self._state:
            return
        tasks = state["tasks"]
        units = []
        for unit in dict.fromkeys(t["unit"] for t in tasks):
            group = [t for t in tasks if t["unit"] == unit]
            units.append({"name": unit, "title": group[0]["unitName"], "total": len(group),
                          "done": sum(t["status"] == "done" for t in group)})
        if units != self._units:
            self._units = units
            self.unitsChanged.emit()
        if self._unit != "all" and not any(u["name"] == self._unit for u in self._units):
            self._unit = "all"
        scoped = [t for t in tasks if self._unit == "all" or t["unit"] == self._unit]
        counts = {"all": len(scoped), "pending": sum(t["status"] != "done" for t in scoped),
                  "done": sum(t["status"] == "done" for t in scoped),
                  "required": sum(t["required"] for t in scoped)}
        visible = [t for t in scoped if (
            self._query in (f'{t["title"]} {t["section"]} {t["unit"]} {score_text(t.get("score"))} ' + (
                "不计分" if t["scored"] is False else "计分未知" if t["scored"] is None else "计分")).casefold()) and (
            self._filter == "all" or self._filter == "pending" and t["status"] != "done"
            or self._filter == "done" and t["status"] == "done"
            or self._filter == "required" and t["required"])]
        statuses = {"done": "已完成", "doing": "进行中", "todo": "未开始", "unknown": "待确认"}
        rows = [dict(t, taskId=t["id"], chosen=t["selected"], isRequired=t["required"],
                     statusName=statuses.get(t["status"], "待确认"),
                     scoreText=f'{score_text(t.get("score"))} 分' if t.get("score") is not None else "",
                     scoreAbnormal=bool(t.get("score_abnormal")),
                     selectable=not (state["excludeUngraded"] and t["scored"] is False))
                for t in visible]
        previous_group = None
        for row in rows:
            section = task_section_label(row["section"], row["title"])
            group = (row["unit"], section)
            label = " / ".join(part for part in (row["unit"], section) if part) if self._unit == "all" else section
            row["sectionHeader"] = label if group != previous_group else ""
            previous_group = group
        self.task_model.update(rows)
        selected = [t for t in tasks if t["selected"]]
        selectable = [t for t in visible if not (state["excludeUngraded"] and t["scored"] is False)]
        selected_visible = sum(t["selected"] for t in visible)
        self._summary = {
            "counts": counts, "visible": len(visible), "selected": len(selected),
            "selectedUnits": len(set(t["unit"] for t in selected)),
            "selectableVisible": len(selectable),
            "selectedVisible": selected_visible, "selectedHidden": len(selected) - selected_visible,
            "allChecked": bool(selectable) and all(t["selected"] for t in selectable),
            "someChecked": any(t["selected"] for t in selectable),
            "total": len(tasks),
            "unitTitle": scoped[0]["unitName"] if self._unit != "all" and scoped else "",
        }
        self._state = state
        self.changed.emit()


class NativeModernGUI(WorkbenchController):
    def mainloop(self, *, screenshot=None, close_after=None):
        account_id = _argv_value("--account-id")
        config_path = (_argv_value("--account-config") or str(PROJECT_ROOT / "config.json"))
        QQuickStyle.setStyle("Basic")
        app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
        app.setApplicationName("UCampus helper")
        app.setOrganizationName("UCampus helper")
        app.setWindowIcon(QIcon(str(QML_DIR / "icons" / "app.svg")))
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
        configure_ui_font(app)
        log_dir = account_log_dir()
        log_path = log_dir / "native-ui.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        qt_logger = logging.getLogger("UnipusAI.Native")
        qt_logger.setLevel(logging.WARNING)
        qt_logger.propagate = False
        log_file = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
        log_file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        qt_logger.addHandler(log_file)

        def qt_message(kind, context, message):
            if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                qt_logger.warning("%s:%s %s", context.file or "Qt", context.line, message)
                print(f"Qt: {message}", file=sys.stderr)

        previous_handler = qInstallMessageHandler(qt_message)
        engine = QQmlApplicationEngine()
        bridge = NativeBridge(self)
        config_editor = ConfigEditor(config_path)
        engine.rootContext().setContextProperty("configEditor", config_editor)
        engine.rootContext().setContextProperty("workbench", bridge)
        engine.rootContext().setContextProperty("taskModel", bridge.task_model)
        engine.rootContext().setContextProperty("accountId", account_id or "")
        pulse = QTimer()
        pulse.timeout.connect(lambda: None)
        pulse.start(100)
        signals = [signal.SIGINT]
        if hasattr(signal, "SIGBREAK"):
            signals.append(signal.SIGBREAK)
        previous_signals = {sig: signal.getsignal(sig) for sig in signals}
        for sig in signals:
            signal.signal(sig, lambda *_: app.quit())
        app.aboutToQuit.connect(bridge.timer.stop)
        app.aboutToQuit.connect(self.close)
        deferred = []
        def schedule(milliseconds, callback):
            timer = QTimer(bridge)
            timer.setSingleShot(True)
            timer.timeout.connect(callback)
            timer.start(milliseconds)
            deferred.append(timer)
        try:
            engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
            if not engine.rootObjects():
                raise RuntimeError(f"QML 界面加载失败，诊断日志：{log_path}")
            engine.setIncubationController(None)
            window = engine.rootObjects()[0]
            if screenshot:
                def capture():
                    destination = Path(screenshot).resolve()
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if not window.grabWindow().save(str(destination)):
                        qt_logger.warning("截图保存失败：%s", destination)
                schedule(1000, capture)
            if close_after:
                schedule(close_after, app.quit)
            result = app.exec()
        finally:
            pulse.stop()
            bridge.timer.stop()
            for timer in deferred:
                timer.stop()
            app.aboutToQuit.disconnect(bridge.timer.stop)
            app.aboutToQuit.disconnect(self.close)
            for sig, previous in previous_signals.items():
                signal.signal(sig, previous)
            self.close()
            delete_qt_object(engine)
            delete_qt_object(bridge)
            qInstallMessageHandler(previous_handler)
            qt_logger.removeHandler(log_file)
            log_file.close()
        return result
