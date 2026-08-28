"""CLI orchestrator: 从 Google Patents 提取专利并渲染为英文 markdown。

将抓取(gp_fetcher)、解析(gp_parser)、渲染(gp_markdown)串联成命令行工具。
"""

import argparse
import os
import re
import sys
from pathlib import Path

from gp_errors import GPError, InvalidPatentIdError
from gp_fetcher import GpFetcher
from gp_markdown import render_markdown
from gp_parser import GpParser

# 请求间隔与重试次数的共享默认值(供 build_parser 与其它逻辑复用)。
DEFAULT_DELAY = 0.5
DEFAULT_RETRIES = 3

# Google Patents 专利 ID:1-2 个字母开头,后接至少 6 位数字,再允许字母数字。
# 严格限定字符集,天然排除路径分隔符 / 与 \、点号、空白等,杜绝路径遍历。
_PATENT_ID_RE = re.compile(r"^[A-Za-z]{1,2}\d{6,}[A-Za-z0-9]*$")


def is_valid_patent_id(pid: str) -> bool:
    """专利 ID 是否合法(匹配 Google Patents ID 样式且不含路径元字符)。"""
    return bool(pid) and bool(_PATENT_ID_RE.match(pid))


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        description="从 Google Patents 提取专利为英文 markdown"
    )
    parser.add_argument(
        "ids",
        nargs="*",
        metavar="ids",
        help="一个或多个专利 ID(如 US10656857B2)",
    )
    parser.add_argument(
        "--list",
        dest="list_file",
        metavar="FILE",
        help="批量 ID 文件路径(每行一个;以 # 开头为注释;空行忽略)",
    )
    parser.add_argument(
        "--out",
        dest="out",
        metavar="DIR",
        required=True,
        help="输出目录(不存在则自动创建)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"每次请求之间秒数(默认 {DEFAULT_DELAY})",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"每个请求的重试次数(默认 {DEFAULT_RETRIES})",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="输出详细进度与失败明细"
    )
    return parser


def collect_ids(ids, list_file=None) -> list:
    """收集要抓取的专利 ID 列表。

    返回位置参数 ids 的副本,若给定 list_file 则读取并附加每一行
    (跳过以 "#" 开头的注释行与空行)。
    """
    result = list(ids)
    if list_file:
        with open(list_file, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                result.append(line)
    return result


def scrape_patent_to_file(
    patent_id, out_dir, *, html=None, fetcher=None, parser=None
) -> Path:
    """抓取、解析并渲染单个专利到目标目录中的 <id>.md,原子写入。

    若 html 为 None 则通过 fetcher 发起网络抓取;解析器与渲染器均可注入。
    先写入临时文件再 os.replace 重命名,保证原子性。
    """
    if not is_valid_patent_id(patent_id):
        # 在任何路径拼接之前校验,确保输出不可能逃逸 out_dir。
        raise InvalidPatentIdError(f"Invalid patent id: {patent_id!r}")

    if html is None:
        if fetcher is None:
            fetcher = GpFetcher()
        html = fetcher.fetch(patent_id)

    if parser is None:
        parser = GpParser(patent_id)
    data = parser.parse(html)
    md = render_markdown(data)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    tmp_path = out_dir / f"{patent_id}.md.tmp"
    final_path = out_dir / f"{patent_id}.md"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(md)
        os.replace(tmp_path, final_path)
    except BaseException:
        # 写入或重命名失败时清理残留临时文件,避免留下陈旧 .md.tmp
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return final_path


def main(argv=None) -> int:
    """CLI 入口:逐个抓取专利,汇总成功/失败,返回退出码。"""
    args = build_parser().parse_args(argv)
    ids = collect_ids(args.ids, args.list_file)

    if not ids:
        print("No patent IDs provided", file=sys.stderr)
        return 1

    fetcher = GpFetcher(delay=args.delay, retries=args.retries)

    ok = 0
    fails = []
    for pid in ids:
        try:
            if not is_valid_patent_id(pid):
                # 不合法的 ID(如路径遍历)单独报告为 FAIL,批次继续。
                raise InvalidPatentIdError(f"Invalid patent id: {pid!r}")
            scrape_patent_to_file(pid, args.out, fetcher=fetcher)
            ok += 1
            if args.verbose:
                print(f"OK {pid}")
        except GPError as e:
            # 已知错误:直接展示消息。
            fails.append((pid, str(e)))
            print(f"FAIL {pid}: {e}")
        except Exception as e:
            # 任何非预期失败(磁盘写满、权限、解析 bug 等)也不应中止整批。
            fails.append((pid, f"{type(e).__name__}: {e}"))
            print(f"FAIL {pid}: {type(e).__name__}: {e}")

    print(f"\nSummary: {ok} succeeded, {len(fails)} failed")
    if args.verbose and fails:
        for pid, reason in fails:
            print(f"- {pid}: {reason}")

    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
