"""配置的默认值与字段分组。

DEFAULT_CONFIG 放在单独模块里，让账号库（account_store）和界面（native_ui）
共用同一份键名表，避免两边各写一份、改一边忘另一边。

字段分两组：

* CREDENTIAL_KEYS —— 每个账号独有的登录凭据，必须各填一份；
* SHARED_KEYS     —— 其余全部设置（模型、接口地址、阈值、浏览器、TTS 等），
                     统一写在 accounts/shared.json，所有账号共用。
"""

DEFAULT_CONFIG = {
    "username": "",
    "password": "",
    "url": "https://uai.unipus.cn/sso/index.html?service=https%3A%2F%2Fucloud.unipus.cn%2Fhome",
    "token_full": "",
    "api_key": "",
    "base_url": "",
    "model": "",
    "max_tokens": 32768,
    "temperature": 0.3,
    "record_score_threshold": 70,
    "score_threshold": 80,
    "debug_mode": False,
    "tts_engine": "auto",
    "tts_voice": "",
    "tts_proxy": "",
    "browser": "edge",
    "screenshot": False,
    # 后台运行：不弹浏览器窗口、不弹工作台窗口，全部在后台跑
    "headless": True,
    # 后台模式要直接跳到课程目录页（从首页自动找课程不可靠，填一次最稳）
    "course_url": "",
    # 后台模式下扫到任务就自动开始答题，不用人工点「开始」
    "auto_start": True,
}

# 每个账号独有的登录信息（token_full 是可选的手工 token，也属于某个账号）
CREDENTIAL_KEYS = ("username", "password", "token_full")

# 统一写在公共配置里的其余字段
SHARED_KEYS = tuple(key for key in DEFAULT_CONFIG if key not in CREDENTIAL_KEYS)
