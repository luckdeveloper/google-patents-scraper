"""网络抓取模块:负责向 Google Patents 发起 HTTP 请求并获取页面 HTML。

包含限速、重试和异常包装逻辑,是整个工具的网络层入口。
"""

import time

import requests

from gp_errors import HTTPStatusError, RetryExhaustedError

# Chrome 桌面版 User-Agent 字符串。
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

BASE_URL = "https://patents.google.com/patent/{id}/en"

# 可重试的 HTTP 状态码:限流 / 临时性服务端错误。
RETRYABLE_STATUSES = {429, 403, 500, 502, 503, 504}

# Google Patents 始终以 UTF-8 输出页面;header 未带 charset 时 requests 默认按
# ISO-8859-1 解码会把 UTF-8 花引号等误判为乱码,故强制按 UTF-8 解码内容字节。
PAGE_ENCODING = "utf-8"

# 单个请求的超时秒数。
DEFAULT_TIMEOUT = 30


class GpFetcher:
    """负责抓取专利页面的客户端,内置限流与重试。"""

    def __init__(
        self,
        delay: float = 0.5,
        retries: int = 3,
        user_agent: str = DEFAULT_UA,
    ):
        self.delay = delay
        self.retries = retries
        self.session = requests.Session()
        self.session.headers["User-Agent"] = user_agent

    def build_url(self, patent_id: str) -> str:
        """按专利 ID 构造抓取 URL。"""
        return BASE_URL.format(id=patent_id)

    def _sleep_before_request(self) -> None:
        """每次请求前限流等待 delay 秒。"""
        if self.delay > 0:
            time.sleep(self.delay)

    def fetch(self, patent_id: str) -> str:
        """抓取指定专利的页面 HTML。

        返回 HTTP 200 的页面文本;否则在重试耗尽后抛出异常。
        """
        url = self.build_url(patent_id)
        last_exc = None

        for attempt in range(self.retries + 1):
            self._sleep_before_request()
            try:
                resp = self.session.get(url, timeout=DEFAULT_TIMEOUT)
            except requests.RequestException as exc:
                last_exc = exc
            else:
                if resp.status_code == 200:
                    # 用 UTF-8 显式解码,而非 resp.text(其 encoding 可能被误判为
                    # ISO-8859-1 导致花引号乱码)。
                    return resp.content.decode(PAGE_ENCODING)
                if resp.status_code not in RETRYABLE_STATUSES:
                    raise HTTPStatusError(
                        f"HTTP {resp.status_code} for {url}",
                        resp.status_code,
                        url,
                    )
                last_exc = HTTPStatusError(
                    f"HTTP {resp.status_code} for {url}",
                    resp.status_code,
                    url,
                )

            # 重试之间指数退避。
            if attempt < self.retries:
                time.sleep(self.delay * (2 ** attempt))

        raise RetryExhaustedError(
            f"Failed to fetch {url} after {self.retries + 1} attempt(s)"
        ) from last_exc