from __future__ import annotations

"""模型接口自检。

管理面板和后台工作台都用它，免得两处各判断一套。
返回的 detail 是服务端原话（比如 "Model Not Exist"），
用户改配置时看得到到底哪一项不对。
"""

import json
import os
import re
import time
import urllib.error
import urllib.request

# 校园站点走直连（本机代理连不上 ucontent.unipus.cn，会 TLS 握手失败），
# 但 AI 接口不动 —— 用户可能是靠代理访问 OpenAI 的。
_NO_PROXY_HOSTS = ("unipus.cn", "unipus.com")
_no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
if not all(host in _no_proxy for host in _NO_PROXY_HOSTS):
    _merged = ",".join([p for p in (_no_proxy, *_NO_PROXY_HOSTS) if p])
    os.environ["NO_PROXY"] = _merged
    os.environ["no_proxy"] = _merged

_CONTROL = re.compile(r"[\x00-\x1f\x7f\u200b\u200c\u200d\ufeff]")


def _clean(value):
    """去掉粘贴带进来的不可见字符（NUL、零宽空格…）。

    这些东西肉眼看不见，但会原样发给服务端并换来一个 400，
    所以探测前和落盘前都要清掉。
    """
    return _CONTROL.sub("", "" if value is None else str(value)).strip()


def _detail_from(text):
    """从接口返回的 JSON / 纯文本里挖出人话。"""
    text = (text or "").strip()
    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001
        return re.sub(r"\s+", " ", text)[:160]
    for key in ("error", "detail", "message"):
        value = data.get(key) if isinstance(data, dict) else None
        if isinstance(value, dict):
            value = value.get("message") or value.get("detail") or value.get("code")
        if isinstance(value, list) and value:
            first = value[0]
            value = first.get("message") if isinstance(first, dict) else first
        if value:
            return re.sub(r"\s+", " ", str(value))[:160]
    return re.sub(r"\s+", " ", text)[:160]


def _post(base_url, api_key, model, max_tokens):
    base = _clean(base_url).rstrip("/")
    body = {"model": _clean(model),
            "messages": [{"role": "user", "content": "ping"}]}
    if max_tokens:
        body["max_tokens"] = max_tokens
    request = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + _clean(api_key)})
    started = time.monotonic()
    # 走默认 opener：代理策略交给 NO_PROXY（见 UnipusAI_Helper 模块级设置），
    # 校园站点直连、AI 接口按用户代理配置走，两边都不误伤。
    with urllib.request.urlopen(request, timeout=20) as response:
        response.read(64)
    return (time.monotonic() - started) * 1000


def fail_label(code, detail):
    """把 HTTP 状态翻译成一句用户能照着改的话。"""
    if code in (401, 403):
        return "API Key 无效 · %d%s" % (code, " · " + detail if detail else "")
    if code == 404:
        return "接口地址不对 · 404（应填到 /v1 为止，例如 https://api.deepseek.com/v1）"
    if code == 400:
        return "接口拒绝 · 400%s" % (" · " + detail if detail else "")
    if code == 429:
        return "请求过多被限流 · 429"
    if code >= 500:
        return "接口服务端错误 · %d%s" % (code, " · " + detail if detail else "")
    return "接口异常 · %d%s" % (code, " · " + detail if detail else "")


def probe(base_url, api_key, model):
    """返回 {ok, status, detail, elapsed_ms}。status 是给人看的一句话。"""
    base_url = _clean(base_url)
    api_key = _clean(api_key)
    model = _clean(model)
    if not base_url:
        return {"ok": False, "status": "还没填 API 地址", "detail": "", "elapsed_ms": 0}
    if not api_key:
        return {"ok": False, "status": "还没填 API Key", "detail": "", "elapsed_ms": 0}
    if not model:
        return {"ok": False, "status": "还没填模型名称", "detail": "", "elapsed_ms": 0}
    try:
        elapsed = _post(base_url, api_key, model, 1)
        return {"ok": True, "status": "接口正常 · %.1f s" % (elapsed / 1000),
                "detail": "", "elapsed_ms": elapsed}
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = _detail_from(exc.read().decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            detail = ""
        # 有些网关嫌 max_tokens=1 太小（"max_tokens must be greater than 1"），
        # 去掉这个字段再试一次，别把"探测参数不合规"误报成"接口坏了"。
        if exc.code == 400:
            try:
                elapsed = _post(base_url, api_key, model, 0)
                return {"ok": True, "status": "接口正常 · %.1f s" % (elapsed / 1000),
                        "detail": "", "elapsed_ms": elapsed}
            except urllib.error.HTTPError as again:
                try:
                    retry_detail = _detail_from(again.read().decode("utf-8", "replace"))
                except Exception:  # noqa: BLE001
                    retry_detail = ""
                detail = retry_detail or detail
                return {"ok": False, "status": fail_label(again.code, detail),
                        "detail": detail, "elapsed_ms": 0}
            except Exception as boom:  # noqa: BLE001
                return {"ok": False, "status": "接口连不上 · %s" % type(boom).__name__,
                        "detail": str(boom)[:160], "elapsed_ms": 0}
        return {"ok": False, "status": fail_label(exc.code, detail),
                "detail": detail, "elapsed_ms": 0}
    except Exception as exc:  # noqa: BLE001
        name = type(exc).__name__
        hint = ""
        if "timeout" in name.lower():
            hint = "（超时，检查网络或代理）"
        elif "ssl" in name.lower():
            hint = "（TLS 握手失败，地址可能写错了）"
        elif "url" in name.lower():
            hint = "（地址格式不对，应以 http:// 或 https:// 开头）"
        return {"ok": False, "status": "接口连不上 · %s%s" % (name, hint),
                "detail": str(exc)[:160], "elapsed_ms": 0}
