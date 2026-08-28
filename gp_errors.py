class GPError(Exception):
    """工具内所有自定义异常的基类。"""


class FetchError(GPError):
    """网络层失败。"""


class HTTPStatusError(FetchError):
    """页面返回非 200 状态码。"""

    def __init__(self, message: str, status_code: int, url: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class NetworkRequestError(FetchError):
    """连接级失败(超时、DNS、SSL 等)。非重试性结构错误,供上层识别。"""


class RetryExhaustedError(FetchError):
    """重试耗尽后仍失败。"""


class ParseError(GPError):
    """解析层失败。"""


class InvalidPatentIdError(GPError):
    """专利 ID 不合法(可能用于路径遍历注入,或格式错误)。"""


class PatentNotFound(ParseError):
    """请求页有效但未找到对应专利内容(可能被反爬拦截)。"""


class FieldMissingError(ParseError):
    """关键字段在页面中缺失。"""

    def __init__(self, field: str, message: str = ""):
        super().__init__(message or f"Missing required field: {field}")
        self.field = field


class RenderError(GPError):
    """markdown 渲染层失败。"""