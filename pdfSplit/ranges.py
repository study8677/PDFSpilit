"""Validate one-based input and build bounded, zero-based page groups."""

import re

_NUMBER = r"[1-9][0-9]{0,8}"
_SEGMENT = re.compile(rf"({_NUMBER})(?:\s*-\s*({_NUMBER}))?")


class InvalidSelection(ValueError):
    """A safe, user-facing validation message."""


def parse_page_ranges(
    raw: str, total_pages: int, *, max_ranges: int = 200, max_total_pages: int = 2000
) -> list[range]:
    if len(raw) > 4096 or raw.count(",") >= max_ranges:
        raise InvalidSelection(f"范围过长，最多可填写 {max_ranges} 段、4096 个字符。")
    groups = []
    count = 0
    for part in raw.split(","):
        match = _SEGMENT.fullmatch(part.strip())
        if not match:
            raise InvalidSelection("请输入正整数页码，不能留空，例如 1-3, 5。")
        start = int(match[1])
        end = int(match[2] or match[1])
        if not start <= end <= total_pages:
            raise InvalidSelection(f"页码须在 1 至 {total_pages} 之间，起始页不能大于结束页。")
        count += end - start + 1
        if count > max_total_pages:
            raise InvalidSelection(f"累计输出不能超过 {max_total_pages} 页，重复页也会计入。")
        groups.append(range(start - 1, end))
    return groups


def plan_split(
    mode: str,
    pages: int,
    *,
    ranges: str,
    interval: str,
    max_ranges: int,
    max_files: int,
    max_pages: int,
) -> list[range]:
    if mode == "custom":
        return parse_page_ranges(
            ranges, pages, max_ranges=min(max_ranges, max_files), max_total_pages=max_pages
        )
    if mode == "single":
        step = 1
    elif mode == "interval":
        if not re.fullmatch(_NUMBER, interval) or int(interval) > pages:
            raise InvalidSelection(f"间隔必须是 1 至 {pages} 之间的正整数。")
        step = int(interval)
    else:
        raise InvalidSelection("请选择有效的拆分方式。")
    if pages > max_pages or (pages + step - 1) // step > max_files:
        raise InvalidSelection(f"最多输出 {max_files} 份文件、{max_pages} 页，请调整拆分方式。")
    return [range(i, min(i + step, pages)) for i in range(0, pages, step)]
