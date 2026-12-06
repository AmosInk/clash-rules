#!/usr/bin/env python3
"""生成「走代理域名」的 AAAA 过滤名单，用于防止 IPv6 直连泄漏。

名单与分流规则同源：只取默认选项指向代理节点的分组所引用的 ruleset URL。
前提：IPv6 不经过 Clash（redir / HTTP 代理只接管 IPv4），直连流量走本地 IPv6。
因此对名单内域名不返回 AAAA，浏览器自然回落 IPv4 走代理；名单外域名照常返回 AAAA。

用法：
  python3 scripts/gen_aaaa_filter.py --stats
  python3 scripts/gen_aaaa_filter.py --format mosdns  --out aaaa.mosdns.txt
  python3 scripts/gen_aaaa_filter.py --format dnsmasq --out aaaa.dnsmasq.conf
  python3 scripts/gen_aaaa_filter.py --format adguard --out aaaa.adguard.txt
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INI = ROOT / "Config" / "ClashConfig.ini"

# 首选项是这些的分组属于直连或拦截，不参与 AAAA 过滤
DIRECT_FIRST = {"DIRECT", "REJECT"}
# 兜底排除：目标无法枚举的分组
SKIP_GROUPS = {"🐟 漏网之鱼"}

DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


def resolves_to_direct(name, firsts, seen=None):
    """沿首选项链解析：最终落到 DIRECT/REJECT 的视为直连分组。"""
    seen = seen or set()
    if name in seen:
        return False
    seen.add(name)
    first = firsts.get(name)
    if first is None:
        return False
    if first in DIRECT_FIRST:
        return True
    if first in firsts:
        return resolves_to_direct(first, firsts, seen)
    return False


def parse_ini(text):
    """返回 (分组名 -> 首选项, 分组名 -> ruleset URL 列表)。"""
    firsts = {}
    urls = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("custom_proxy_group="):
            parts = line.split("`")
            name = parts[0].split("=", 1)[1].strip()
            first = parts[2].strip() if len(parts) > 2 else ""
            if first.startswith("[]"):
                first = first[2:]
            firsts[name] = first
        elif line.startswith("ruleset="):
            name, _, target = line.split("=", 1)[1].partition(",")
            name, target = name.strip(), target.strip()
            if target.startswith("http"):
                urls.setdefault(name, []).append(target)
    return firsts, urls


def fetch(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "clash-rules/aaaa-filter"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_rules(text):
    """返回 (域名集合, 关键字集合, 被跳过的规则行数)。"""
    domains, keywords, skipped = set(), set(), 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        parts = [p.strip() for p in line.split(",")]
        kind = parts[0].upper()
        if kind in ("DOMAIN", "DOMAIN-SUFFIX") and len(parts) >= 2:
            value = parts[1].lower().strip(".")
            if DOMAIN_RE.match(value):
                domains.add(value)
            else:
                skipped += 1
        elif kind == "DOMAIN-KEYWORD" and len(parts) >= 2 and parts[1]:
            keywords.add(parts[1].lower())
        else:
            skipped += 1
    return domains, keywords, skipped


def render(fmt, domains, keywords):
    if fmt == "plain":
        lines = sorted(domains)
    elif fmt == "mosdns":
        lines = [f"domain:{d}" for d in sorted(domains)]
        lines += [f"keyword:{k}" for k in sorted(keywords)]
    elif fmt == "dnsmasq":
        # dnsmasq 的 address=/x/:: 只对 AAAA 返回 ::，A 记录不受影响
        lines = [f"address=/{d}/::" for d in sorted(domains)]
        if keywords:
            lines.append("# dnsmasq 不支持 keyword 匹配，以下关键字需手工处理：")
            lines += [f"# keyword: {k}" for k in sorted(keywords)]
    elif fmt == "adguard":
        lines = [f"||{d}^" for d in sorted(domains)]
    else:
        raise SystemExit(f"未知格式：{fmt}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成走代理域名的 AAAA 过滤名单")
    ap.add_argument("--format", default="mosdns",
                    choices=["mosdns", "dnsmasq", "adguard", "plain"])
    ap.add_argument("--out", help="输出文件；缺省打印到标准输出")
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--stats", action="store_true", help="只打印分组与条数统计")
    ap.add_argument("--allow-partial", action="store_true",
                    help="有 URL 抓取失败时仍输出（默认失败即退出 2）")
    args = ap.parse_args(argv)

    text = INI.read_text(encoding="utf-8")
    firsts, urls = parse_ini(text)

    plan = []
    for name, group_urls in urls.items():
        if name in SKIP_GROUPS or resolves_to_direct(name, firsts):
            continue
        plan.append((name, group_urls))

    if not plan:
        raise SystemExit("没有解析到任何代理分组，检查 ClashConfig.ini")

    domains, keywords = set(), set()
    failures = []
    print(f"代理分组 {len(plan)} 个，规则集 URL {sum(len(u) for _, u in plan)} 个", file=sys.stderr)

    for name, group_urls in sorted(plan):
        before = len(domains)
        for url in group_urls:
            try:
                content = fetch(url, args.timeout)
            except Exception as exc:  # noqa: BLE001
                failures.append((url, str(exc)))
                print(f"抓取失败：{url} -> {exc}", file=sys.stderr)
                continue
            d, k, skipped = parse_rules(content)
            domains |= d
            keywords |= k
            if args.stats:
                print(f"  {name:12s} {url.rsplit('/', 1)[-1]:28s} 域名 {len(d):5d} "
                      f"关键字 {len(k):3d} 跳过 {skipped:4d}", file=sys.stderr)
        if args.stats:
            print(f"  {name:12s} 新增 {len(domains) - before} 条", file=sys.stderr)

    print(f"合计：域名 {len(domains)} 条，关键字 {len(keywords)} 条，失败 {len(failures)} 个",
          file=sys.stderr)

    if failures and not args.allow_partial:
        print("存在抓取失败，未生成名单。修复网络或加 --allow-partial 后再试。", file=sys.stderr)
        return 2
    if args.stats:
        return 0

    output = render(args.format, domains, keywords)
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"已写入 {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
