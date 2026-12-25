"""离线检查行程。支持相对分钟或同一时区的日期时间，输入格式见 references/format.md。"""
import argparse
import json
import sys
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

FORMAT = "%Y-%m-%d %H:%M"


def minutes(n):
    if type(n) is not int or n < 0:
        raise ValueError("时长和相对分钟应为非负整数")
    return n


def point(value, relative):
    if relative:
        return minutes(value)
    if not isinstance(value, str):
        raise ValueError("同组不能混用相对分钟和日期时间")
    return datetime.strptime(value, FORMAT)


def delta(n, relative):
    return n if relative else timedelta(minutes=n)


def display(t):
    return f"第 {t} 分钟" if isinstance(t, int) else t.strftime(FORMAT)


def money(n):
    if isinstance(n, bool):
        raise ValueError("金额应为非负数字")
    value = Decimal(str(n))
    if not value.is_finite() or value < 0:
        raise ValueError("金额应为非负数字")
    return value


def audit(data, last=None, earlier=None):
    errors, report, chains = [], [], {}
    if not data["chains"]:
        raise ValueError("至少提供一组行程")
    for name, rows in data["chains"].items():
        if len(rows) < 2 or rows[-1][2] != 0:
            raise ValueError(f"{name} 至少需要两个节点，末行时长为零")
        relative = type(rows[0][0]) is int
        index, times, durations = {}, [], []
        for i, (date, label, need) in enumerate(rows):
            if not isinstance(label, str) or not label.strip() or label in index:
                raise ValueError(f"{name} 节点需有不重复的名称")
            index[label] = i
            times.append(point(date, relative))
            durations.append(minutes(need))
            if i:
                diff = times[i] - times[i - 1]
                available = diff if relative else int(diff.total_seconds() // 60)
                missing = durations[i - 1] - available
                if missing > 0:
                    errors.append(f"{name} · {rows[i - 1][1]} → {label} 缺 {missing} 分钟")
        chains[name] = relative, index, times, durations
        report.append(f"{name} · 已检查 {len(rows) - 1} 段")

    limits = data.get("deadlines", [])
    if (last is not None or earlier is not None) and len(limits) != 1:
        raise ValueError("单次模拟需恰好一个截止条件")
    for rule in limits:
        name = rule["chain"]
        relative, index, times, durations = chains[name]
        start, end = rule["start"], rule["end"]
        i, j = index[start], index[end]
        if i >= j:
            raise ValueError("截止条件的终点应排在起点之后")
        cutoff = point(rule["last"], relative)
        if last is not None:
            cutoff = point(int(last) if relative else last, relative)
        if earlier is not None:
            cutoff -= delta(minutes(earlier), relative)
        target = cutoff - delta(minutes(rule["margin"]), relative)
        duration = delta(sum(durations[i:j]), relative)
        latest = target - duration
        if "cap" in rule:
            latest = min(latest, point(rule["cap"], relative))
        report.append(f"{name} · 最迟在{display(latest)}{start} · 最迟在{display(target)}{end}")
        # Keep explicit waits in the durations. Check planned arrival separately
        # so that spare gaps between legs do not hide a late connection.
        diff = max(times[i] - latest, times[j] - target)
        shift = diff if relative else int(diff.total_seconds() // 60)
        if shift > 0:
            errors.append(f"{name} · 需提前或缩减 {shift} 分钟，重排后复核")
        if latest < times[0]:
            errors.append(f"{name} · 截止条件早于行程起点，需改线")

    budget = data.get("budget")
    if budget is not None:
        limit = money(budget["limit"])
        reserve = money(budget.get("reserve", 0))
        if not limit or not budget["items"]:
            raise ValueError("预算上限应为正数且需列出项目")
        for label, changes in [(None, {}), *budget.get("scenarios", {}).items()]:
            items = {**budget["items"], **changes}
            total = sum((money(n) for n in items.values()), Decimal(0))
            gross = total + reserve
            if total >= limit:
                status = "达到或超过上限"
            elif gross >= limit:
                status = "含机动款触及或超过上限"
            else:
                status = "低于上限"
            report.append(f"{label or '主线'} · {total:.2f} 元 · 含机动款 {gross:.2f} 元 · {status}")
            if label is None and gross >= limit:
                errors.append("主线预算" + status)
    return report, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    change = parser.add_mutually_exclusive_group()
    change.add_argument("--last", help="临时指定截止点，与原数据同格式")
    change.add_argument("--earlier", type=int, help="模拟截止时间提前的分钟数")
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8-sig"), parse_float=Decimal)
        report, errors = audit(data, args.last, args.earlier)
    except (OSError, KeyError, IndexError, TypeError, AttributeError, ValueError,
            OverflowError, InvalidOperation) as exc:
        print(f"请检查输入 · {exc}", file=sys.stderr)
        return 2
    for line in report:
        print(line)
    for error in errors:
        print("需调整 ·", error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
