# clash-rules

个人 Clash 分流规则仓库。规则文件在本仓库维护，由 [subconverter](https://github.com/tindy2013/subconverter) 依据 `Config/ClashConfig.ini` 生成最终订阅。

## 目录结构

| 路径 | 说明 |
|---|---|
| `Config/ClashConfig.ini` | subconverter 的 INI：规则标志位（`ruleset=`）与分组标志位（`custom_proxy_group=`） |
| `Ruleset/*.list` | 自有规则集，每行一条 Clash 规则，`#` 开头为注释 |
| `scripts/check_rules.py` | INI 与 Ruleset 一致性校验 |
| `docs/network-notes.md` | 网络分层排查方法与本次排查记录 |
| `docs/recommended-config.md` | 推荐配置（DNS、AAAA 过滤、节点选择、安全项） |
| `AGENTS.md` | 项目专属工程约束，给 Agent 读，人类可跳过 |
| `CHANGELOG.md` | 版本账本 |

## 自有规则集

| 文件 | 对应分组 | 内容 |
|---|---|---|
| `Ruleset/AI.list` | 💬 Ai平台 | AI 服务（ChatGPT、OpenCode、Civitai 等） |
| `Ruleset/WorkBuddy.list` | 💬 WorkBuddy | 腾讯 WorkBuddy / CodeBuddy 国际版 |
| `Ruleset/SelfProxy.list` | ✈️ SelfProxy | 个人优先走代理的域名 |
| `Ruleset/SelfDirect.list` | 🎯 全球直连 | 个人优先直连的域名 |
| `Ruleset/ServerProxy.list` | ✈️ ServerProxy | 自有服务器（域名与 IP） |

## 订阅

规则集 URL 固定指向 `refs/heads/main`，推送后客户端重新拉取订阅才生效：

```
https://raw.githubusercontent.com/AmosInk/clash-rules/refs/heads/main/Ruleset/<文件名>.list
```

`Config/ClashConfig.ini` 是 subconverter 的输入，不是 Clash 的最终配置；客户端需要的是 subconverter 生成的 YAML。

## 加一条规则

1. 选对文件：新服务优先建独立 `.list`；属于既有分组的加到对应文件。
2. 只写有证据的域名：优先 `DOMAIN-SUFFIX`。`IP-CIDR` 仅用于自有服务器这类独占 IP；落在 CDN 共享段上的服务按 IP 收录会误伤无关站点。
3. 同一条规则不要同时出现在两个自有文件里——先命中的 `ruleset` 会吞掉后者。
4. 校验并推送：

```sh
python3 scripts/check_rules.py   # 必须输出 PASS
git commit -am "feat: 说明"       # CHANGELOG.md 需同提交补条目
git push origin main
```

## 部署 AAAA 过滤

```sh
AAAA_HOSTS="<ssh 目标1> <ssh 目标2>" ./scripts/deploy_aaaa.sh
```

生成名单、下发到各设备的 dnsmasq、重启并自检（AAAA 应为 `::`、A 记录应正常），任一台失败自动回滚。详见 [推荐配置](docs/recommended-config.md)。

## 新增分组

规则标志位与分组标志位的分组名必须逐字符一致（含 emoji 与空格），两处都要改：

```ini
ruleset=💬 分组名,https://raw.githubusercontent.com/AmosInk/clash-rules/refs/heads/main/Ruleset/xxx.list
custom_proxy_group=💬 分组名`select`[]🚀 节点选择`[]DIRECT
```

改完跑 `python3 scripts/check_rules.py`，它会报出「规则引用了但不存在的分组」。

## 生成 AAAA 过滤名单（防 IPv6 直连泄漏）

IPv6 不经过代理时，走代理的域名若解析出 AAAA 会经本地 IPv6 直连，暴露真实归属。用本脚本从**分流规则本身**生成名单，保证「禁 AAAA 的域名集合 = 走代理的域名集合」：

```sh
python3 scripts/gen_aaaa_filter.py --stats              # 先看分组与条数
python3 scripts/gen_aaaa_filter.py --format mosdns --out aaaa.mosdns.txt
python3 scripts/gen_aaaa_filter.py --format dnsmasq --out aaaa.dnsmasq.conf
python3 scripts/gen_aaaa_filter.py --format adguard --out aaaa.adguard.txt
```

判定规则：默认选项是 `DIRECT`/`REJECT` 的分组不参与过滤（沿首选项链传递解析，如 `📺 哔哩哔哩` → `🎯 全球直连` → `DIRECT`，故 B 站不受影响）；`🐟 漏网之鱼` 因目标无法枚举而排除，这一点属已知缺口。任一条规则集抓取失败时脚本以退出码 2 结束，不产出半份名单。

配套必须做：在路由器上封掉对外的 DoH/DoT（TCP 853 与常见 DoH 域名），否则客户端自带 DoH 会绕过路由 DNS 拿到真实 AAAA。

## 来源

规则来自公开上游（`ACL4SSR/ACL4SSR`、`blackmatrix7/ios_rule_script`）与自行验证的结果。个人使用，不提供订阅服务。

## 文档

- [网络排查笔记](docs/network-notes.md)：分层排查方法（解析层 / 连接层 / 站点层）、真实案例定位过程与判读表。
- [推荐配置](docs/recommended-config.md)：DNS 与 `respect-rules` 推荐值、AAAA 过滤部署与回滚、WARP 节点的适用边界、安全与运维清单。
