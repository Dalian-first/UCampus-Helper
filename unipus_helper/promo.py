"""店铺广告：从 dalilong.top 拉几个在售商品，做成面板底部的滚动广告。

为什么不用 QML 的 XMLHttpRequest 去拉
------------------------------------
QML 的 XHR 走 Qt 网络栈，而 Qt 会继承系统代理。本机常见的 Clash / v2ray
把 127.0.0.1 的某个端口设成系统代理，而这个代理连不上国内图床和店铺域名，
于是请求整段失败、广告条永远空着。所以 JSON 在这里用 urllib 显式直连拉取，
图片再交给 Qt（见 account_manager.launch_manager 里的 NoProxy 设置）。

拿不到网也不该影响主功能：一切异常都吞掉并返回空列表，面板照常用。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

# 店铺首页：广告条右边的「逛逛店铺」跳这里
SHOP_HOME = "https://dalilong.top"

_API = "https://dalilong.top/user/api/index/commodity?categoryId=0"

# 详情页前缀，点广告跳商品页
_ITEM_PREFIX = "https://dalilong.top/item/"

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# 这个店铺的接口不快也不稳：实测同一台机器上冷连接要 16 秒，快的时候 0.6 秒，
# 而且大约一半的请求直接吐 502（0.5 秒就返回）。所以重试次数给足——失败那几次
# 很便宜（半秒），成功一次就够；原来 timeout=8 且只请求一次，广告栏经常是空的。
_TIMEOUT = 25
_RETRIES = 6


def _as_float(value) -> float:
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def _as_int(value) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def fetch_promos(limit: int = 8) -> list[dict]:
    """拉在售商品，按「推荐 → 销量」排好返回，失败返回空列表。

    返回的每一项都是纯 dict，可以直接塞进 QML 的 ListModel：
    id / title / cover / price / sold / stock / link / soldOut
    """
    # 显式空 ProxyHandler：不吃系统代理。校园/店铺/图床都在国内，直连最快，
    # 而本机那个代理连不上它们（会 TLS 握手失败）。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    payload = None
    for attempt in range(_RETRIES):
        request = urllib.request.Request(
            _API,
            headers={
                "User-Agent": _UA,
                "Accept": "application/json, text/plain, */*",
                "Referer": SHOP_HOME + "/",
                "Connection": "close",
            },
        )
        try:
            with opener.open(request, timeout=_TIMEOUT) as response:
                payload = json.loads(response.read().decode("utf-8", "replace"))
            break
        except Exception as exc:          # 超时 / 502 / 连接被重置都重试
            if attempt + 1 < _RETRIES:
                # 502 是半秒就回来的，只有真的超时才值得多等一会儿
                time.sleep(0.4 if "502" not in str(exc) else 0.3)
    if payload is None:
        # 店铺挂了不该影响主功能，安静地不给广告就行
        return []

    items = payload.get("data") or []
    if not isinstance(items, list):
        return []

    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        # status=1 才是上架；hide=1 是不在列表里显示
        if _as_int(item.get("status")) != 1 or _as_int(item.get("hide")):
            continue
        pid = _as_int(item.get("id"))
        title = str(item.get("name") or "").strip()
        if not pid or not title:
            continue
        stock = str(item.get("stock") or "").strip()
        rows.append({
            "id": pid,
            "title": title,
            "cover": str(item.get("cover") or "").strip(),
            "price": str(item.get("price") or "").strip(),
            "sold": _as_int(item.get("order_sold")),
            "stock": stock,
            "link": f"{_ITEM_PREFIX}{pid}",
            "soldOut": stock == "已售罄",
            "recommend": _as_int(item.get("recommend")),
        })

    rows.sort(key=lambda row: (row["soldOut"], -row["recommend"], -row["sold"]))
    return rows[:limit]


def item_link(item_id) -> str:
    """商品详情链接；给 QML 兜底用。"""
    return f"{_ITEM_PREFIX}{_as_int(item_id)}"
