"""多账号账号库。

磁盘布局：

    <PROJECT_ROOT>/accounts/shared.json          公共配置（模型、接口、阈值、浏览器…所有账号共用）
    <PROJECT_ROOT>/accounts/accounts.json        账号清单（只记 id / 显示名 / 创建时间）
    <PROJECT_ROOT>/accounts/<id>/login.json      该账号的登录信息（账号 / 密码 / 可选 Token）
    <PROJECT_ROOT>/accounts/<id>/config.json     运行时配置 = 公共配置 + 登录信息（程序自动生成，别手改）
    <PROJECT_ROOT>/logs/accounts/<id>/*.log      该账号日志

设计取舍
--------
* 只有登录信息按账号分开填，其余设置统一写一份，改了立刻对全部账号生效。
* 子进程（UnipusAI_Helper.py --account-config）仍然只读一个完整 config.json，
  所以每次改公共配置或登录信息后，都把合并结果"物化"回各账号的 config.json，
  子进程侧零改动，不会因为配置分家而出现两套读取逻辑。
* config.json 是派生产物：手工改它会在下次保存时被覆盖。要改请改 shared.json / login.json，
  或者直接用面板。
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path

from .config_defaults import CREDENTIAL_KEYS, DEFAULT_CONFIG, SHARED_KEYS
from .paths import PROJECT_ROOT

ACCOUNTS_ROOT = PROJECT_ROOT / "accounts"
REGISTRY_PATH = ACCOUNTS_ROOT / "accounts.json"
SHARED_CONFIG = ACCOUNTS_ROOT / "shared.json"
LEGACY_CONFIG = PROJECT_ROOT / "config.json"
# 老式「项目根目录下直接放 config.json」对应的账号 id：固定值，避免每保存一次就多一条账号
LEGACY_ACCOUNT_ID = "acc-legacy"
LEGACY_LABEL = "默认账号"
DEFAULT_LABEL = "账号"


def _new_id() -> str:
    return "acc-" + uuid.uuid4().hex[:10]


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def clean_text(value) -> str:
    """去掉粘贴带进来的控制字符。

    从网页/聊天窗口复制 API Key、地址、模型名时经常混进不可见字符
    （NUL、\x01、零宽空格…）。这些字符肉眼看不见，但会被原样发到服务端，
    服务端就回一个语焉不详的 400。所以这里统一在存取两端清一遍。
    """
    text = "" if value is None else str(value)
    kept = []
    for ch in text:
        code = ord(ch)
        if code < 32 or code == 127:            # C0 控制字符与 DEL
            continue
        if code in (0x200B, 0x200C, 0x200D, 0xFEFF):  # 零宽空格 / 零宽连接符 / BOM
            continue
        kept.append(ch)
    return "".join(kept).strip()


def _read_json(path: Path) -> dict:
    """读 json；utf-8-sig 兼容记事本写出来的 BOM。"""
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
    os.replace(temporary, path)


def _registry_payload(accounts) -> dict:
    return {"version": 1, "accounts": list(accounts)}


# ---------------------------------------------------------------- 路径


def account_dir(account_id: str) -> Path:
    return ACCOUNTS_ROOT / account_id


def config_path(account: dict) -> Path:
    return account_dir(account["id"]) / "config.json"


def login_path(account: dict) -> Path:
    return account_dir(account["id"]) / "login.json"


def log_dir(account: dict) -> Path:
    return PROJECT_ROOT / "logs" / "accounts" / account["id"]


# ---------------------------------------------------------------- 公共配置


def load_shared_config() -> dict:
    """公共配置；缺文件时返回一份默认值（不含登录字段）。"""
    data = dict(DEFAULT_CONFIG)
    for key in CREDENTIAL_KEYS:
        data[key] = ""
    stored = _read_json(SHARED_CONFIG)
    for key in SHARED_KEYS:
        if key in stored:
            value = stored[key]
            data[key] = clean_text(value) if isinstance(value, str) else value
    return data


def save_shared_config(values: dict) -> dict:
    """只保留公共字段后落盘，并把结果物化到所有账号的 config.json。"""
    data = load_shared_config()
    data.update({key: values[key] for key in SHARED_KEYS if key in values})
    for key in SHARED_KEYS:
        if isinstance(data.get(key), str):
            data[key] = clean_text(data[key])
    payload = {key: data[key] for key in SHARED_KEYS}
    _atomic_write(SHARED_CONFIG, payload)
    materialize_all(load_accounts())
    return data


def shared_ready(values: dict | None = None) -> bool:
    data = values if values is not None else load_shared_config()
    return all(str(data.get(key) or "").strip() for key in ("api_key", "base_url", "model"))


# ---------------------------------------------------------------- 登录信息


def load_credentials(account: dict) -> dict:
    """单个账号的登录信息；老版本把全套配置写在 config.json 里，这里兼容读出来。"""
    stored = _read_json(login_path(account))
    if not stored:
        legacy = _read_json(config_path(account))
        stored = {key: legacy.get(key, "") for key in CREDENTIAL_KEYS if key in legacy}
    return {key: clean_text(stored.get(key)) for key in CREDENTIAL_KEYS}


def save_credentials(account: dict, values: dict, *, target: Path | None = None) -> dict:
    """写 login.json 并物化 config.json；target 指定时把合并结果再写一份过去。

    target 用于"程序没走账号库、直接指定 config.json"的老启动方式。
    """
    data = {key: clean_text(values.get(key)) for key in CREDENTIAL_KEYS}
    account_dir(account["id"]).mkdir(parents=True, exist_ok=True)
    _atomic_write(login_path(account), data)
    merged = effective_config(account)
    _atomic_write(config_path(account), merged)
    if target is not None and Path(target).resolve() != config_path(account).resolve():
        _atomic_write(Path(target), merged)
    return data


def credentials_ready(account: dict) -> bool:
    data = load_credentials(account)
    if str(data.get("token_full") or "").strip():
        return True
    return bool(str(data.get("username") or "").strip() and str(data.get("password") or "").strip())


def account_username(account: dict) -> str:
    return str(load_credentials(account).get("username") or "").strip()


# ---------------------------------------------------------------- 合并与物化


def effective_config(account: dict) -> dict:
    """公共配置 + 该账号登录信息 = 子进程要读的完整配置。"""
    data = load_shared_config()
    data.update(load_credentials(account))
    return data


def materialize(account: dict) -> Path:
    """把合并结果写回 config.json（子进程只认这一个文件）。"""
    path = config_path(account)
    _atomic_write(path, effective_config(account))
    return path


def materialize_all(accounts=None) -> None:
    for account in accounts if accounts is not None else load_accounts():
        try:
            materialize(account)
        except OSError:
            continue


def is_configured(account: dict) -> bool:
    """登录信息填了、公共配置（模型三项）也填了，才算能启动。"""
    return credentials_ready(account) and shared_ready()


# ---------------------------------------------------------------- 账号清单


def _normalize(entry: dict) -> dict | None:
    """容错读取：字段缺失或非法就当这条不存在。"""
    if not isinstance(entry, dict):
        return None
    account_id = str(entry.get("id") or "").strip()
    if not account_id or "/" in account_id or "\\" in account_id:
        return None
    label = str(entry.get("label") or "").strip() or DEFAULT_LABEL
    created = str(entry.get("created") or "").strip()
    return {"id": account_id, "label": label, "created": created}


def load_accounts() -> list[dict]:
    """读账号清单；首次运行把老的单账号 config.json 迁移成第一个账号。"""
    accounts: list[dict] = []
    if REGISTRY_PATH.exists():
        payload = _read_json(REGISTRY_PATH)
        raw = payload.get("accounts") if payload else []
        for entry in raw or []:
            normalized = _normalize(entry)
            if normalized:
                accounts.append(normalized)

    known = {account["id"] for account in accounts}
    # 目录在、清单里没有的账号（手工拷进来或清单被删）也补回来
    if ACCOUNTS_ROOT.exists():
        for child in sorted(ACCOUNTS_ROOT.iterdir()):
            if not child.is_dir() or child.name in known:
                continue
            if not (child / "config.json").exists() and not (child / "login.json").exists():
                continue
            accounts.append({"id": child.name, "label": child.name, "created": ""})
            known.add(child.name)

    if not accounts and LEGACY_CONFIG.exists():
        migrated = _migrate_legacy()
        if migrated:
            accounts.append(migrated)

    if accounts:
        save_accounts(accounts)
        _ensure_shared(accounts)
    return accounts


def _ensure_shared(accounts) -> None:
    """shared.json 还不存在时，从已有账号的老 config.json 里把公共字段收上来。"""
    if SHARED_CONFIG.exists():
        return
    seed: dict = {}
    for account in accounts:
        legacy = _read_json(config_path(account))
        if not seed and str(legacy.get("api_key") or "").strip():
            seed = {key: legacy[key] for key in SHARED_KEYS if key in legacy}
    payload = dict(load_shared_config())
    payload.update(seed)
    _atomic_write(SHARED_CONFIG, {key: payload[key] for key in SHARED_KEYS})
    for account in accounts:
        legacy = _read_json(config_path(account))
        if legacy and not login_path(account).exists():
            _atomic_write(login_path(account),
                          {key: str(legacy.get(key) or "") for key in CREDENTIAL_KEYS})
        materialize(account)


def _migrate_legacy() -> dict | None:
    """把 <PROJECT_ROOT>/config.json 拆成"默认账号 + 公共配置"（原文件保留不动）。"""
    try:
        legacy = _read_json(LEGACY_CONFIG)
        account = {"id": LEGACY_ACCOUNT_ID, "label": LEGACY_LABEL, "created": _now()}
        account_dir(account["id"]).mkdir(parents=True, exist_ok=True)
        _atomic_write(login_path(account),
                      {key: str(legacy.get(key) or "") for key in CREDENTIAL_KEYS})
        if not SHARED_CONFIG.exists():
            payload = dict(load_shared_config())
            payload.update({key: legacy[key] for key in SHARED_KEYS if key in legacy})
            _atomic_write(SHARED_CONFIG, {key: payload[key] for key in SHARED_KEYS})
        materialize(account)
        return account
    except OSError:
        return None


def save_accounts(accounts) -> None:
    _atomic_write(REGISTRY_PATH, _registry_payload(
        [{"id": a["id"], "label": a.get("label", DEFAULT_LABEL),
          "created": a.get("created", "")} for a in accounts]))


def add_account(label: str = "") -> dict:
    accounts = load_accounts()
    account_id = _new_id()
    directory = account_dir(account_id)
    directory.mkdir(parents=True, exist_ok=True)
    label = (label or "").strip() or _next_default_label(accounts)
    account = {"id": account_id, "label": label, "created": _now()}
    accounts.append(account)
    save_accounts(accounts)
    materialize(account)
    return account


def _next_default_label(accounts) -> str:
    used = {a.get("label") for a in accounts}
    for index in range(1, 100):
        candidate = f"账号 {index}"
        if candidate not in used:
            return candidate
    return f"账号 {int(time.time())}"


def rename_account(account_id: str, label: str) -> bool:
    accounts = load_accounts()
    changed = False
    for account in accounts:
        if account["id"] == account_id:
            account["label"] = (label or "").strip() or account["label"]
            changed = True
    if changed:
        save_accounts(accounts)
    return changed


def remove_account(account_id: str, *, delete_files: bool = True) -> bool:
    accounts = load_accounts()
    remaining = [a for a in accounts if a["id"] != account_id]
    if len(remaining) == len(accounts):
        return False
    save_accounts(remaining)
    if delete_files:
        for target in (account_dir(account_id), log_dir({"id": account_id})):
            shutil.rmtree(target, ignore_errors=True)
    return True


def ensure_account_dir(account: dict) -> Path:
    directory = account_dir(account["id"])
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def ensure_account(account_id: str, label: str = "") -> dict:
    """按 id 取账号，没有就登记一条（用于「按 config.json 路径反查账号」）。"""
    accounts = load_accounts()
    for account in accounts:
        if account["id"] == account_id:
            return account
    account = {"id": account_id, "label": (label or "").strip() or account_id,
               "created": _now()}
    accounts.append(account)
    save_accounts(accounts)
    ensure_account_dir(account)
    return account
