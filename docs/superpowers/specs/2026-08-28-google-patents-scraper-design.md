# Google Patents 专利抓取工具 — 设计文档

**日期**: 2026-08-28
**状态**: 已确认

## 1. 目标

从 [Google Patents](https://patents.google.com/) 提取专利文档全文，保存为**英文原文 markdown**（不做翻译，不生成附图）。

- 使用 Python 实现
- 专利 ID 通过命令行参数传入（支持单 ID 与批量 ID 列表）
- 每个专利的 markdown 保存到指定输出目录

### 范围外（明确不做）
- 中文翻译（现有 `md_format/` 下的中文翻译文件由其他流程生成，不在本工具职责内）
- 附图/图片下载与嵌入
- 第三方专利 API（PatentsView/Espacenet）

## 2. 架构

技术选型：**requests + BeautifulSoup(lxml) 静态解析**，不引入无头浏览器。

```
google_patents/
├── scraper.py          # CLI 入口:解析参数,编排单/批量流程
├── gp_fetcher.py        # 网络层:HTTP 请求 + UA伪装 + 重试 + 限速
├── gp_parser.py         # 解析层:BS4 抽取专利结构化字段
├── gp_markdown.py       # 渲染层:结构化数据 → markdown
├── gp_errors.py         # 自定义异常层级
├── requirements.txt     # requests, beautifulsoup4, lxml
└── tests/               # 离线测试(fixture HTML)
    ├── fixtures/US10656857B2.html
    └── test_*.py
```

### 组件职责（单点职责）

| 模块 | 输入 | 输出 | 依赖 |
|---|---|---|---|
| `scraper.py` | CLI 参数（IDs / 列表文件 / --out） | 编排调用 | gp_fetcher, gp_parser, gp_markdown |
| `gp_fetcher.py` | 专利 ID | HTML 字符串 / 响应 | requests |
| `gp_parser.py` | HTML 字符串 | `GPData` dataclass | bs4 / lxml |
| `gp_markdown.py` | `GPData` | markdown 文本 | — |
| `gp_errors.py` | — | 异常类 | — |

### 数据流

```
CLI 参数 → 解析 ID 列表 → [逐 ID: fetch(GP_URL) → parse(HTML) → GPData → render_md() → 写文件]
```

### 核心数据结构 `GPData`(dataclass)

```
id: str
title: str
inventors: list[str]
assignee: str
application_number: str
application_date: str
publication_date: str
grant_date: str
ipc_codes: list[str]
cpc_codes: list[str]
abstract: str
claims: list[str]
description_sections: list[{heading: str, text: str}]
figures: list[str]          # 仅文字描述(可选)
```

## 3. 异常处理

自定义异常层级，统一来自网络、解析、渲染、CLI 的失败：

```
GPError                          # 基类
├── FetchError                   # 网络层失败
│   ├── HTTPStatusError          # 非 200 响应(429/403/404)
│   ├── NetworkRequestError      # 连接超时/DNS/SSL
│   └── RetryExhaustedError      # 重试 N 次后仍失败
├── ParseError                   # 解析失败
│   ├── PatentNotFound           # 页面存在但无该专利/被反爬拦截
│   └── FieldMissingError        # 关键字段缺失(标题、摘要等)
└── RenderError                  # markdown 渲染失败
```

策略：
- **可重试异常**（NetworkRequestError、HTTP 429）：指数退避重试，最多 `--retries`（默认 3）次
- **不可重试**（HTTP 404、PatentNotFound、InvalidPatentIdError）：立即失败，清晰报错
- **429/403 反爬**：放慢请求间隔；持续失败则提示用户稍后重试
- **反爬/无效页识别**：HTTP 200 但无正常专利内容的空壳页（无 `DC.title` 且无 abstract/claims 区）在解析层判定为 `PatentNotFound`，而非字段缺失错误
- **专利 ID 校验**：输出前校验 `^[A-Za-z]{1,2}\d{6,}[A-Za-z0-9]*$`，不合法则记为失效并报 `InvalidPatentIdError`，杜绝路径遍历
- **批次容错**：单专利失败不终止批次，记录失败原因，继续下一项；结束输出汇总
- **原子写入**：先写临时文件，成功后再改名，绝不产生半写 markdown

## 4. CLI 与批量编排

```
usage: scraper.py [-h] --out DIR {id}...
       scraper.py [-h] --out DIR --list FILE

从 Google Patents 提取专利为英文 markdown

输入(二选一):
  id          一个或多个专利 ID，如 US10656857B2
  --list FILE 从文件批量读取 ID(每行一个)

选项:
  --out DIR        输出目录(必填，不存在则创建)
  --delay SEC      请求间隔(默认 0.5s)
  --retries N      最大重试次数(默认 3)
  --verbose, -v    详细日志
```

### 编排行为
- 逐专利处理：fetch → parse → render → 写文件；单条失败不中断批次
- 结束打印汇总：`成功 N 个，失败 M 个`，列失败 ID 及原因
- 文件名规范：`<专利ID>.md`（如 `US10656857B2.md`）

## 5. Markdown 输出结构

提取原始英文，非翻译：

```
# <Patent ID> - <Title>

## Patent Bibliographic Information
| 字段 | 值 |
|---|---|
| Inventors | ... |
| Assignee | ... |
| Application # | ... |
| Filed | ... |
| Publication / Grant date | ... |
| IPC / CPC | ... |

## Abstract
<abstract text>

## Claims
1. ...
2. ...

## Detailed Description
<section text>
```

### 渲染规则
- 表格中 `|` 转义为 `\|`
- 附图描述作为可选 `Figures` 节（仅文字描述）
- 纯文本输出，无嵌套渲染依赖

## 6. 测试策略（无网络依赖）

- 保存 1~2 份真实抓取 HTML 到 `tests/fixtures/`，供离线测试
- `test_parser.py`：用 fixture 验证字段抽取
- `test_markdown.py`：验证渲染结构 / 转义
- `test_scraper.py`：mock HTTP，验证限速 / 重试 / 批量容错
- 网络层真实请求做少量冒烟测试（可选，非必需）