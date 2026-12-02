"""多账号管理面板。

设计要点
--------
Selenium + Qt 的界面句柄都无法在进程间共享，所以并发靠"每个账号一个子进程"实现：
面板只负责账号清单、启动 / 停止、显示各账号状态，真正的浏览与答题在子进程里跑。

子进程命令：

    <python|exe> --account-config <...>/config.json --account-id <id> --log-dir <...>

面板本身不导入 selenium / torch，启动很快；重依赖只在子进程里加载。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QAbstractListModel, QModelIndex, QObject, Property, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon
from PySide6.QtNetwork import QNetworkProxyFactory
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from . import account_store, promo
from .paths import PROJECT_ROOT, QML_DIR

# 同屏最多同时跑几个账号，避免一次性拉起一堆浏览器把内存吃光
MAX_CONCURRENT = 4

STATUS_IDLE = "未启动"
STATUS_STARTING = "启动中"
STATUS_RUNNING = "运行中"
STATUS_STOPPED = "已停止"
STATUS_ERROR = "异常退出"


def _child_command(account: dict, background: bool | None = None) -> list[str]:
    """构造子进程命令；打包成 exe 后 sys.executable 就是程序自身。

    background=True 时传 --headless：不加载 Qt 工作台，登录阶段浏览器窗口还是
    可见的（图形验证码只有人看得见才过得去），登录成功后子进程自己把窗口藏起来，
    之后全程在后台跑，进度写 headless.log 供面板读。
    --profile-dir 两种模式都传：登录态写在账号自己的 profile 目录里，
    所以「首次登录」过完验证码，后台模式能直接复用，不用再过一次。
    """
    if getattr(sys, "frozen", False):
        base = [sys.executable]
    else:
        base = [sys.executable, str(PROJECT_ROOT / "UnipusAI_Helper.py")]
    if background is None:
        background = bool(account_store.effective_config(account).get("headless", False))
    command = base + [
        "--account-config", str(account_store.config_path(account)),
        "--account-id", account["id"],
        "--log-dir", str(account_store.log_dir(account)),
        "--profile-dir", str(account_store.account_dir(account["id"]) / "profile"),
        "--skip-check",
    ]
    if background:
        command.append("--headless")
    else:
        # 前台跑（首次登录）：配置里 headless=true 时也要压住后台分支，
        # 否则浏览器还是无窗口，人没法过验证码。
        command.append("--gui")
    return command


class AccountProgress:
    """从子进程的 headless.log 尾巴里读出「现在在干什么」。

    子进程是完全独立的进程，面板拿不到它内存里的状态，所以进度只能从它写的
    日志里读。这里只增量读新增的字节（记账 offset），800ms 一次的定时器扫
    一遍开销很小，也不会把日志文件整个读进内存。

    为什么不让子进程另写一个 progress.json：日志本来就是它唯一的对外输出，
    再开一个文件就多一套格式要维护；而且这样老版本的子进程也能被读到进度。
    """

    # [3/26] [必修] · Unit 3 · Section A / Critical thinking
    _TASK = re.compile(r"\[(\d+)/(\d+)\]\s*(.+)$")
    # 词汇跟读 [12/68] tend -> OK
    _VOCAB = re.compile(r"词汇跟读\s*\[(\d+)/(\d+)\]")
    # 播放进度: 288/327 秒
    _PLAY = re.compile(r"播放进度:\s*(\d+)/(\d+)\s*秒")
    _SCORE = re.compile(r"得分\s*([0-9]+(?:\.[0-9]+)?)")
    # 日志每行都带 "[21:33:07] " 前缀；只认时分秒，
    # 不能见 "[...] " 就切，否则 "[3/26] 任务名" 会被当成时间戳切掉。
    _STAMP = re.compile(r"^\[\d{1,2}:\d{2}:\d{2}\]\s*")

    def __init__(self) -> None:
        self.offset = 0
        self.status = ""      # 一行「正在做什么」
        self.detail = ""      # 第二行补充（任务名 / 分数）
        self.ratio = 0.0      # 整批任务的完成比例（只在看到 [N/M] 任务行时更新）
        self.has_ratio = False
        self.updated = 0.0

    def reset(self) -> None:
        self.__init__()

    def ingest(self, path) -> None:
        """读 path 里 offset 之后的新内容并更新状态。文件不存在就静默返回。"""
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if size < self.offset:      # 日志被清掉或换了一份
            self.offset = 0
        if size == self.offset:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
                self.offset = handle.tell()
        except OSError:
            return
        for raw in chunk.splitlines():
            line = self._STAMP.sub("", raw.strip())
            if line:
                self._apply(line)
        self.updated = time.time()

    def _apply(self, line: str) -> None:
        # 词汇跟读那行也带 "[12/68]"，必须先判它，
        # 否则会被当成任务序号显示成「第 12 / 68 个任务」。
        # 但它只是当前这一个任务内部的张数，不改整批任务的进度条 ——
        # 否则进度条会在「第 3/26 个任务」和「34/68 张」之间来回跳。
        match = self._VOCAB.search(line)
        if match:
            current, total = int(match.group(1)), int(match.group(2))
            self.status = f"词汇跟读 {current} / {total} 张"
            return

        match = self._TASK.search(line)
        if match:
            index, total, title = int(match.group(1)), int(match.group(2)), match.group(3)
            self.status = f"第 {index} / {total} 个任务"
            self.detail = title.strip()[:90]
            self.ratio = index / total if total else 0.0
            self.has_ratio = bool(total)
            return

        match = self._PLAY.search(line)
        if match:
            current, total = int(match.group(1)), int(match.group(2))
            self.status = f"看视频 {current} / {total} 秒"
            return

        match = self._SCORE.search(line)
        if match and ("得分" in line or "成绩" in line):
            self.detail = f"最近得分 {match.group(1)}"
            return

        # 其它行当「现在在做什么」用。
        if line.startswith("答题结束"):
            # 这是工作台每轮收尾都会打的一句，不代表进度。
            # 让它盖掉「第 N / M 个任务」的话，进度会显示成收尾状态。
            return
        if len(line) <= 90 and not line.startswith(("=", "-", "*")):
            self.status = line


class AccountRowModel(QAbstractListModel):
    """面板里的一行：账号 + 它当前进程状态。"""

    fields = ("accountId", "label", "username", "configured", "credentials", "status",
              "running", "busy", "detail", "progress", "progressRatio", "hasProgress")
    roles = {Qt.UserRole + i + 1: name.encode() for i, name in enumerate(fields)}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def roleNames(self):
        return self.roles

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        name = self.roles.get(role)
        return self.rows[index.row()].get(name.decode()) if name else None

    def replace(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class AccountSession:
    """一个账号的运行期状态：子进程句柄 + 起来的时间 + 从日志读出的进度。"""

    def __init__(self, account: dict):
        self.account = account
        self.process: subprocess.Popen | None = None
        self.started_at = 0.0
        self.status = STATUS_IDLE
        self.detail = ""
        self.progress = AccountProgress()

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, background: bool | None = None) -> None:
        if self.running:
            return
        command = _child_command(self.account, background)
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        environment = dict(os.environ)
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONUNBUFFERED"] = "1"
        account_store.ensure_account_dir(self.account)
        account_store.log_dir(self.account).mkdir(parents=True, exist_ok=True)
        # 新进程的日志是新的一份，进度要从头读
        self.progress.reset()
        self.process = subprocess.Popen(
            command,
            cwd=str(account_store.account_dir(self.account["id"])),
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        self.started_at = time.time()
        self.status = STATUS_STARTING
        self.detail = f"PID {self.process.pid}"

    def stop(self) -> None:
        process = self.process
        if process is None:
            self.status = STATUS_STOPPED
            return
        if process.poll() is None:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   capture_output=True, timeout=8,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    process.terminate()
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                pass
        self.process = None
        self.status = STATUS_STOPPED
        self.detail = ""

    def refresh(self) -> None:
        """由面板的定时器驱动，把进程存活情况翻译成人能看的状态。

        顺带把子进程日志里新写的行读进 progress —— 后台模式看不到窗口，
        这一行就是用户唯一能看见的「它到底在动没动」。
        """
        process = self.process
        self.progress.ingest(account_store.log_dir(self.account) / "headless.log")
        if process is None:
            if self.status not in (STATUS_STOPPED, STATUS_IDLE):
                self.status = STATUS_STOPPED
            return
        code = process.poll()
        if code is None:
            elapsed = int(time.time() - self.started_at)
            self.status = STATUS_RUNNING if elapsed >= 3 else STATUS_STARTING
            minutes, seconds = divmod(elapsed, 60)
            self.detail = f"PID {process.pid} · " + (
                f"{minutes} 分 {seconds} 秒" if minutes else f"{seconds} 秒")
            return
        self.process = None
        self.status = STATUS_STOPPED if code == 0 else STATUS_ERROR
        self.detail = "" if code == 0 else f"退出码 {code}"

    def row(self) -> dict:
        credentials = account_store.credentials_ready(self.account)
        progress = self.progress
        return {
            "accountId": self.account["id"],
            "label": self.account.get("label") or account_store.DEFAULT_LABEL,
            "username": account_store.account_username(self.account) or "（未填写账号）",
            "credentials": credentials,
            "configured": credentials and account_store.shared_ready(),
            "status": self.status,
            "running": self.running,
            "busy": self.status in (STATUS_STARTING, STATUS_RUNNING),
            "detail": self.detail,
            "progress": progress.status if self.running else "",
            "progressRatio": progress.ratio if (self.running and progress.has_ratio) else 0.0,
            "hasProgress": bool(self.running and progress.has_ratio),
        }


class AccountManager(QObject):
    """QML 侧的账号管理桥。"""

    changed = Signal()
    noticeChanged = Signal()
    promoChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model = AccountRowModel(self)
        self._sessions: dict[str, AccountSession] = {}
        self._notice = ""
        self._notice_ok = True
        self._promos: list[dict] = []
        self._timer = QTimer(self)
        self._timer.setInterval(800)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.reload()
        self._load_promos()

    # ---------- 只读属性 ----------

    @Property(QObject, constant=True)
    def rows(self):
        return self.model

    @Property(list, notify=promoChanged)
    def promos(self):
        """底部广告条的商品；拉不到就是空列表，面板照常用。"""
        return self._promos

    def _load_promos(self) -> None:
        """在后台线程拉商品，别让面板启动等一个网络请求。

        拉取失败（没网 / 店铺改了接口）就保持空列表，广告条自己会隐藏。
        """
        def work():
            try:
                rows = promo.fetch_promos(10)
            except Exception:
                rows = []
            if not rows:
                return
            self._promos = rows
            # 从工作线程直接 emit：Qt 会把它排队到 QML 所在线程执行。
            # 不能用 QTimer.singleShot(0, ...) —— 那个线程没有事件循环，
            # 定时器永远不会触发，广告条就一直空着。
            self.promoChanged.emit()

        threading.Thread(target=work, daemon=True, name="promo-fetch").start()

    @Property(str, notify=noticeChanged)
    def notice(self):
        return self._notice

    @Property(bool, notify=noticeChanged)
    def noticeOk(self):
        return self._notice_ok

    @Property(int, constant=True)
    def maxConcurrent(self):
        return MAX_CONCURRENT

    @Property(int, notify=changed)
    def runningCount(self):
        return sum(1 for session in self._sessions.values() if session.running)

    @Property(int, notify=changed)
    def accountCount(self):
        return len(self._sessions)

    @Property(bool, notify=changed)
    def canAddMore(self):
        return len(self._sessions) < 99

    @Property(bool, notify=changed)
    def sharedReady(self):
        """公共配置（API Key / 地址 / 模型）是否已经填好。"""
        return account_store.shared_ready()

    @Property(bool, notify=changed)
    def backgroundMode(self):
        """后台运行：浏览器无窗口 + 不开工作台。开关存在公共配置里。"""
        return bool(account_store.load_shared_config().get("headless", False))

    @Slot(bool)
    def setBackgroundMode(self, enabled):
        shared = account_store.load_shared_config()
        if bool(shared.get("headless", False)) == bool(enabled):
            return
        shared["headless"] = bool(enabled)
        try:
            account_store.save_shared_config(shared)
        except Exception as exc:
            self._say(f"切换后台模式失败：{exc}", False)
            return
        self.reload()
        self._say("已切换到后台运行：浏览器不弹窗口，进度写日志" if enabled
                  else "已切换到前台运行：会打开浏览器与工作台窗口")

    @Property(str, notify=changed)
    def sharedSummary(self):
        shared = account_store.load_shared_config()
        model = str(shared.get("model") or "").strip()
        base = str(shared.get("base_url") or "").strip()
        if not model:
            return "未填写模型，点「公共配置」统一设置"
        return model + ("　·　" + base if base else "")

    # ---------- 内部 ----------

    def _say(self, message: str, ok: bool = True) -> None:
        self._notice = message
        self._notice_ok = ok
        self.noticeChanged.emit()

    def _session(self, account_id: str) -> AccountSession | None:
        return self._sessions.get(account_id)

    def _sync_rows(self) -> None:
        self.model.replace([session.row() for session in self._sessions.values()])
        self.changed.emit()

    def _tick(self) -> None:
        any_running = False
        for session in self._sessions.values():
            was_running = session.running
            session.refresh()
            if was_running != session.running:
                any_running = True
        self._sync_rows()

    def reload(self) -> None:
        """重读账号清单，保留已在跑的进程状态。"""
        accounts = account_store.load_accounts()
        if not accounts:
            # 第一次打开：先给一个空账号，用户直接点「配置」就能开工
            accounts = [account_store.add_account("账号 1")]
        # 让每个账号的 config.json 跟当前的公共配置保持一致：
        # 用户直接改 shared.json 或外部拷进来账号时也能自动对齐。
        account_store.materialize_all(accounts)
        sessions: dict[str, AccountSession] = {}
        for account in accounts:
            existing = self._sessions.get(account["id"])
            if existing:
                existing.account = account
                sessions[account["id"]] = existing
            else:
                sessions[account["id"]] = AccountSession(account)
        for account_id, session in self._sessions.items():
            if account_id not in sessions and session.running:
                sessions[account_id] = session
        self._sessions = sessions
        self._sync_rows()

    # ---------- 槽函数（QML 调用） ----------

    @Slot()
    def refresh(self):
        self.reload()
        self._say("账号列表已刷新")

    @Slot(str)
    def addAccount(self, label):
        account = account_store.add_account(label)
        self._sessions[account["id"]] = AccountSession(account)
        self._sync_rows()
        self._say(f"已新增「{account['label']}」，点行上的「账号密码」填写后即可启动")

    @Slot(str, str)
    def renameAccount(self, account_id, label):
        session = self._session(account_id)
        if not session:
            return
        if account_store.rename_account(account_id, label):
            session.account["label"] = label.strip() or session.account["label"]
            self.reload()
            self._say("账号名已更新")

    @Slot(str)
    def removeAccount(self, account_id):
        session = self._session(account_id)
        if not session:
            return
        if session.running:
            self._say("该账号正在运行，请先停止再删除", False)
            return
        if account_store.remove_account(account_id):
            self._sessions.pop(account_id, None)
            self._sync_rows()
            self._say("账号已删除")

    @Slot(str)
    def startAccount(self, account_id):
        session = self._session(account_id)
        if not session:
            return
        if session.running:
            self._say("该账号已在运行")
            return
        if not account_store.credentials_ready(session.account):
            self._say("请先点「账号密码」填写该账号的登录信息", False)
            return
        if not account_store.shared_ready():
            self._say("请先点「公共配置」填写 API Key、API 地址和模型名称", False)
            return
        if self.runningCount >= MAX_CONCURRENT:
            self._say(f"同时最多运行 {MAX_CONCURRENT} 个账号，请先停止一个", False)
            return
        try:
            session.start()
        except OSError as exc:
            session.status = STATUS_ERROR
            session.detail = str(exc)[:80]
            self._sync_rows()
            self._say(f"启动失败：{exc}", False)
            return
        self._sync_rows()
        self._say(f"「{session.account['label']}」已启动")

    @Slot(str)
    def stopAccount(self, account_id):
        session = self._session(account_id)
        if not session:
            return
        session.stop()
        self._sync_rows()
        self._say(f"「{session.account['label']}」已停止")

    @Slot(str)
    def loginOnce(self, account_id):
        """首次登录：用前台模式跑一次，把登录态写进该账号的 profile 目录，
        之后切回后台模式就能直接复用会话，不用再过验证码。"""
        session = self._session(account_id)
        if not session:
            return
        if session.running:
            self._say("该账号正在运行，请先停止", False)
            return
        if not account_store.credentials_ready(session.account):
            self._say("请先点「账号密码」填写该账号的登录信息", False)
            return
        if self.runningCount >= MAX_CONCURRENT:
            self._say(f"同时最多运行 {MAX_CONCURRENT} 个账号，请先停止一个", False)
            return
        try:
            session.start(background=False)
        except OSError as exc:
            session.status = STATUS_ERROR
            session.detail = str(exc)[:80]
            self._sync_rows()
            self._say(f"启动失败：{exc}", False)
            return
        self._sync_rows()
        self._say(f"「{session.account['label']}」以前台方式启动，登录并过完验证码后点「停止」，"
                  "登录态会保存在该账号目录里")

    @Slot()
    def startAll(self):
        if not self._sessions:
            self._say("还没有账号，请先新增并填写账号密码", False)
            return
        if not account_store.shared_ready():
            self._say("请先点「公共配置」填写 API Key、API 地址和模型名称", False)
            return
        started, skipped = 0, []
        for session in self._sessions.values():
            if session.running:
                continue
            if not account_store.credentials_ready(session.account):
                skipped.append(session.account.get("label") or "未命名")
                continue
            if self.runningCount >= MAX_CONCURRENT:
                skipped.append(session.account.get("label") or "未命名")
                continue
            try:
                session.start()
                started += 1
            except OSError:
                skipped.append(session.account.get("label") or "未命名")
        self._sync_rows()
        if started and skipped:
            self._say(f"已启动 {started} 个账号；跳过（缺账号密码或已达并发上限）：" + "、".join(skipped), True)
        elif started:
            self._say(f"已启动 {started} 个账号")
        else:
            self._say("没有可启动的账号（账号密码未填完或已达并发上限）", False)

    @Slot()
    def stopAll(self):
        stopped = 0
        for session in self._sessions.values():
            if session.running:
                session.stop()
                stopped += 1
        self._sync_rows()
        self._say(f"已停止 {stopped} 个账号" if stopped else "当前没有在运行的账号")

    @Slot(str)
    def openConfig(self, account_id):
        """给账号打开登录信息编辑器（独立小窗口，改完立刻可读）。"""
        session = self._session(account_id)
        if not session:
            return
        if session.running:
            self._say("该账号正在运行，请先停止再改登录信息", False)
            return
        try:
            self._open_editor(session.account)
        except Exception as exc:  # 界面异常不该把面板一起带走
            self._say(f"打开登录信息失败：{exc}", False)

    def _open_editor(self, account: dict) -> None:
        account_store.ensure_account_dir(account)
        from .native_ui import open_account_config
        holder = open_account_config(account, account.get("label") or "")
        self._watch(holder, "accountConfig")

    def _watch(self, holder, key: str) -> None:
        """配置窗保存成功后立刻刷面板，不然状态标签要等下一次刷新才变。"""
        editor = holder.editor(key)
        if editor is None:
            return
        editor.saved.connect(lambda message, ok: self._after_edit(message, ok))

    def _after_edit(self, message: str, ok: bool) -> None:
        self.reload()
        if ok:
            self._say(message)

    @Slot()
    def openShared(self):
        """打开公共配置（模型、接口、阈值等，所有账号共用）。"""
        try:
            from .native_ui import open_shared_config
            holder = open_shared_config()
            self._watch(holder, "sharedConfig")
        except Exception as exc:
            self._say(f"打开公共配置失败：{exc}", False)

    @Slot(str)
    def openExternal(self, url):
        """用系统浏览器打开链接（商品广告、店铺首页）。"""
        target = (url or "").strip()
        if not target:
            return
        if not target.lower().startswith(("http://", "https://")):
            return
        QDesktopServices.openUrl(QUrl(target))

    @Slot(str)
    def openLogFolder(self, account_id):
        """打开该账号的日志目录：后台模式不看窗口，日志是唯一的现场。"""
        session = self._session(account_id)
        if not session:
            return
        try:
            folder = account_store.log_dir(session.account)
            folder.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            self._say(f"已打开日志目录：{folder}")
        except Exception as exc:
            self._say(f"打开日志目录失败：{exc}", False)

    def shutdown(self) -> None:
        self._timer.stop()
        for session in self._sessions.values():
            if session.running:
                session.stop()


def configure_font(app) -> None:
    families = set(QFontDatabase.families())
    preferred = (("Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", "Source Han Sans SC")
                 if sys.platform == "win32" else
                 ("PingFang SC", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei UI"))
    family = next((name for name in preferred if name in families), app.font().family())
    font = QFont(family, 10, QFont.Weight.Medium)
    font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(font)


def launch_manager() -> int:
    """启动账号管理面板（主入口）。"""
    # 广告条的封面图由 Qt 自己下载。Qt 默认继承系统代理，而本机那个
    # Clash/v2ray 代理连不上国内图床（TLS 握手直接失败），图片就全空。
    # 面板本身不访问任何需要代理的地址，关掉系统代理最省事。
    QNetworkProxyFactory.setUseSystemConfiguration(False)

    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    app.setApplicationName("UCampus helper")
    app.setOrganizationName("UCampus helper")
    app.setWindowIcon(QIcon(str(QML_DIR / "icons" / "app.svg")))
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    configure_font(app)

    manager = AccountManager()
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("accounts", manager)
    engine.load(str(QML_DIR / "AccountManager.qml"))
    if not engine.rootObjects():
        raise RuntimeError(f"账号管理界面加载失败：{QML_DIR / 'AccountManager.qml'}")
    app.aboutToQuit.connect(manager.shutdown)
    try:
        return app.exec()
    finally:
        manager.shutdown()
