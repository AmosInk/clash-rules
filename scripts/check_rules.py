#!/usr/bin/env python3
"""校验本仓库 ClashConfig.ini 与 Ruleset/*.list 的一致性。只读，不修改文件。"""
import collections
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent.parent
ini = (root / "Config/ClashConfig.ini").read_text(encoding="utf-8")

rulesets = re.findall(r"^ruleset=([^,]+),(.+)$", ini, re.M)
groups = re.findall(r"^custom_proxy_group=([^`]+)`", ini, re.M)
group_set = set(groups)
rs_names = [g for g, _ in rulesets]

print(f"ruleset 条数: {len(rulesets)}   custom_proxy_group 条数: {len(groups)}")

missing = [g for g in rs_names if g not in group_set]
print("规则引用了但不存在的分组:", missing or "无")

dup_groups = [g for g, c in collections.Counter(groups).items() if c > 1]
print("重复定义的分组:", dup_groups or "无")

dup_rulesets = [(g, u) for (g, u), c in collections.Counter(rulesets).items() if c > 1]
print("重复的 ruleset 行:", dup_rulesets or "无")

ok = True
for g, url in rulesets:
    if "AmosInk/clash-rules" not in url:
        continue
    fn = url.rsplit("/", 1)[-1]
    p = root / "Ruleset" / fn
    if not p.is_file():
        ok = False
    print(f"  本地规则集 {fn:24s} -> {'OK' if p.is_file() else '缺失'}  (分组 {g})")

VALID = (
    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX",
    "IP-CIDR", "IP-CIDR6", "GEOIP", "GEOSITE", "PROCESS-NAME",
    "SRC-IP-CIDR", "DST-PORT", "SRC-PORT", "IP-ASN",
)
dom_re = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
print("\n== Ruleset 文件校验 ==")
for f in sorted((root / "Ruleset").glob("*.list")):
    bad = []
    n = 0
    for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        n += 1
        parts = s.split(",")
        if parts[0] not in VALID:
            bad.append((i, "未知规则类型", s))
        elif len(parts) < 2 or not parts[1].strip():
            bad.append((i, "缺少匹配值", s))
        elif parts[0] in ("DOMAIN", "DOMAIN-SUFFIX") and not dom_re.match(parts[1].strip()):
            bad.append((i, "域名格式可疑", s))
    print(f"{f.name:20s} 规则 {n:3d} 条  " + ("全部通过" if not bad else f"问题 {bad}"))
    if bad:
        ok = False

print("\n== 跨文件重复的匹配值 ==")
seen = collections.defaultdict(list)
for f in sorted((root / "Ruleset").glob("*.list")):
    for line in f.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            seen[s].append(f.name)
dups = {k: v for k, v in seen.items() if len(v) > 1}
for k, v in sorted(dups.items()):
    print(f"  {k:40s} {v}")
if not dups:
    print("  无")

print("\n结论:", "PASS" if ok and not missing and not dup_groups and not dups else "FAIL")
sys.exit(0 if ok and not missing and not dup_groups and not dups else 1)
