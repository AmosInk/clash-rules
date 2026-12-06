#!/usr/bin/env bash
# 生成 AAAA 过滤名单并下发到一台或多台 dnsmasq 设备；部署后自检，失败自动回滚该台。
# 名单来源：scripts/gen_aaaa_filter.py（从 Config/ClashConfig.ini 反查走代理的分组）。
set -euo pipefail

CONF=${AAAA_CONF:-/etc/dnsmasq.d/aaaa-block.conf}
CONFDIR=${AAAA_CONFDIR:-/etc/dnsmasq.d}
PROBE=${AAAA_PROBE_DOMAIN:-workbuddy.ai}
CONTROL=${AAAA_CONTROL_DOMAIN:-ipv6.icanhazip.com}
RESTART_WAIT=${AAAA_RESTART_WAIT:-4}

DRY_RUN=0
HOSTS=()

usage() {
  cat <<'USAGE'
用法: deploy_aaaa.sh [选项] <ssh 目标>...

把 AAAA 过滤名单下发到远端 dnsmasq 设备并自检。失败时自动恢复该台的名单与 confdir。

选项:
  --dry-run            只生成名单并打印计划，不改任何远端
  --probe-domain NAME  验证「AAAA 被压成 ::」用的域名（默认 workbuddy.ai）
  --control-domain N   对照域名，其 AAAA 不应被这条规则影响（默认 ipv6.icanhazip.com）
  -h, --help           显示本帮助

环境变量:
  AAAA_HOSTS           空格分隔的 ssh 目标；命令行未给目标时使用
  AAAA_CONF            远端名单路径，默认 /etc/dnsmasq.d/aaaa-block.conf
  AAAA_CONFDIR         远端 confdir，默认 /etc/dnsmasq.d
  AAAA_RESTART_WAIT    重启 dnsmasq 后等待秒数，默认 4

示例:
  AAAA_HOSTS="owrt-home owrt-proxy" ./scripts/deploy_aaaa.sh
  ./scripts/deploy_aaaa.sh --dry-run owrt-home
  ./scripts/deploy_aaaa.sh owrt-home owrt-proxy
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --probe-domain) PROBE=${2:?缺参数}; shift 2 ;;
    --control-domain) CONTROL=${2:?缺参数}; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "未知选项: $1" >&2; usage >&2; exit 2 ;;
    *) HOSTS+=("$1"); shift ;;
  esac
done

if [ ${#HOSTS[@]} -eq 0 ] && [ -n "${AAAA_HOSTS:-}" ]; then
  read -r -a HOSTS <<< "$AAAA_HOSTS"
fi
if [ ${#HOSTS[@]} -eq 0 ]; then
  echo "没有指定目标。用 <ssh 目标> 参数或 AAAA_HOSTS 环境变量给出。" >&2
  usage >&2
  exit 2
fi

ROOT=$(cd "$(dirname "$0")/.." && pwd)

ssh_run() { ssh -o BatchMode=yes -o ConnectTimeout=8 "$1" "$2"; }

fail_host() { echo "  ✗ $1"; }

echo "== 生成名单 =="
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
python3 "$ROOT/scripts/gen_aaaa_filter.py" --format dnsmasq --out "$tmp"
lines=$(wc -l < "$tmp" | tr -d ' ')
local_md5=$(md5sum "$tmp" | awk '{print $1}')
echo "  $tmp：$lines 行，md5 $local_md5"

failed=0
declare -a RESULT=()

for host in "${HOSTS[@]}"; do
  echo
  echo "== $host =="
  if ! ssh_run "$host" true 2>/dev/null; then
    fail_host "$host 无法 SSH（BatchMode）"; RESULT+=("$host|SKIP|无法 SSH"); failed=1; continue
  fi

  lan=$(ssh_run "$host" "ip -4 -o addr show br-lan 2>/dev/null | sed -n 's/.*inet \([0-9.]*\)\/.*/\1/p' | head -1" || true)
  prev_confdir=$(ssh_run "$host" "uci get dhcp.@dnsmasq[0].confdir 2>/dev/null || true" || true)
  echo "  LAN 探测地址: ${lan:-未取到}  当前 confdir: ${prev_confdir:-未设置}"

  if [ "$DRY_RUN" = "1" ]; then
    echo "  [dry-run] 将写入 $CONF 并确保 confdir=$CONFDIR，然后重启 dnsmasq 并自检"
    RESULT+=("$host|DRY|未改动"); continue
  fi

  backup=""
  changed_confdir=0
  ok=0

  if ssh_run "$host" "test -f $CONF"; then
    backup="/root/aaaa-block.conf.bak.$(date +%s)"
    ssh_run "$host" "cp -f $CONF $backup" && echo "  已备份到 $backup"
  fi

  if ! ssh_run "$host" "mkdir -p $(dirname "$CONF")"; then
    fail_host "$host 创建目录失败"; RESULT+=("$host|FAIL|mkdir"); failed=1; continue
  fi

  if ! ssh_run "$host" "cat > $CONF" < "$tmp"; then
    fail_host "$host 传输失败"; RESULT+=("$host|FAIL|传输"); failed=1; continue
  fi

  remote_md5=$(ssh_run "$host" "md5sum $CONF | awk '{print \$1}'" || true)
  if [ "$remote_md5" != "$local_md5" ]; then
    fail_host "$host md5 不一致（本地 $local_md5 远端 $remote_md5）"
    RESULT+=("$host|FAIL|md5"); failed=1; continue
  fi
  echo "  md5 一致"

  if [ "$prev_confdir" != "$CONFDIR" ]; then
    ssh_run "$host" "uci set dhcp.@dnsmasq[0].confdir='$CONFDIR' && uci commit dhcp" || true
    changed_confdir=1
    echo "  confdir 已设为 $CONFDIR"
  fi

  ssh_run "$host" "/etc/init.d/dnsmasq restart" || true
  sleep "$RESTART_WAIT"

  if ! ssh_run "$host" "pidof dnsmasq >/dev/null"; then
    fail_host "$host 重启后 dnsmasq 未运行"
  elif [ -z "$lan" ]; then
    fail_host "$host 取不到 LAN 地址，无法自检"
  else
    aaaa=$(dig +short +time=3 +tries=1 AAAA "$PROBE" "@$lan" 2>/dev/null | tr '\n' ' ')
    aa=$(dig +short +time=3 +tries=1 A "$PROBE" "@$lan" 2>/dev/null | tr '\n' ' ')
    ctrl=$(dig +short +time=3 +tries=1 AAAA "$CONTROL" "@$lan" 2>/dev/null | tr '\n' ' ')
    echo "  自检 AAAA $PROBE → ${aaaa:-空}"
    echo "  自检 A    $PROBE → ${aa:-空}"
    echo "  对照 AAAA $CONTROL → ${ctrl:-空（若该设备由 Clash 接管属正常）}"
    case "$aaaa" in
      *"::"*)
        if [ -n "$aa" ]; then ok=1; else fail_host "$host A 记录为空，可能误拦了 IPv4"; fi ;;
      *) fail_host "$host AAAA 未返回 ::" ;;
    esac
  fi

  if [ "$ok" = "1" ]; then
    RESULT+=("$host|OK|$lines 行")
    echo "  ✓ 通过"
  else
    echo "  回滚 $host"
    if [ -n "$backup" ]; then
      ssh_run "$host" "cp -f $backup $CONF" || true
    else
      ssh_run "$host" "rm -f $CONF" || true
    fi
    if [ "$changed_confdir" = "1" ]; then
      if [ -n "$prev_confdir" ]; then
        ssh_run "$host" "uci set dhcp.@dnsmasq[0].confdir='$prev_confdir' && uci commit dhcp" || true
      else
        ssh_run "$host" "uci delete dhcp.@dnsmasq[0].confdir; uci commit dhcp" || true
      fi
    fi
    ssh_run "$host" "/etc/init.d/dnsmasq restart" || true
    sleep "$RESTART_WAIT"
    ssh_run "$host" "pidof dnsmasq >/dev/null" && echo "  已回滚，dnsmasq 运行正常" || echo "  ⚠ 回滚后 dnsmasq 仍未运行，需人工介入"
    RESULT+=("$host|ROLLBACK|自检未通过")
    failed=1
  fi
done

echo
echo "== 汇总 =="
printf '%-16s %-10s %s\n' 目标 结果 备注
for row in "${RESULT[@]}"; do
  IFS='|' read -r h s n <<< "$row"
  printf '%-16s %-10s %s\n' "$h" "$s" "$n"
done

exit "$failed"
