# Changelog

## [Unreleased]

### 新增

- 新增 `scripts/gen_aaaa_filter.py`：从 `Config/ClashConfig.ini` 中默认走代理的分组反查规则集，合并生成 AAAA 过滤名单（mosdns / dnsmasq / adguard 三种格式），防止 IPv6 直连泄漏；README 补使用说明与「封 DoH」配套要求。
- 新增 `scripts/deploy_aaaa.sh`：一键生成 AAAA 过滤名单并下发到多台 dnsmasq 设备，部署后自检（AAAA 返回 `::`、A 记录非空），任一台失败自动恢复旧名单与旧 confdir；README 与 `docs/recommended-config.md` 同步补用法。
- 新增 `DOMAIN,lightmake.site` 到 `Ruleset/WorkBuddy.list`：WorkBuddy / CodeBuddy VS Code 插件（`Tencent-Cloud.coding-copilot` 4.12.44272834）的技能市场后端，归属未证实，故只按精确域名收录、不加 `DOMAIN-SUFFIX`。
- 新增 `docs/network-notes.md`：三层证据法（解析层/连接层/站点层）、本次四类真实案例的定位过程与判读表。
- 新增 `docs/recommended-config.md`：DNS 与 respect-rules 推荐值、AAAA 过滤部署与回滚、WARP 节点的适用边界、安全与运维清单。
- `docs/recommended-config.md` 新增「购买某地区的 Gemini 套餐」：三条件（Google 对 IP 的地区判定 / payments profile 国家 / 支付方式）、币种诊断表、出口 IP 方案对照与购买顺序。

### 变更

- 新增 `README.md`：目录结构、自有规则集对照、订阅 URL 形态、加规则与加分组的操作步骤。
- `docs/recommended-config.md` 的「节点选择建议」补充：同一香港 IDC 段被 Google 判成深圳/广州的实测对照表、出口 IP 挑选优先级、链式代理（`dialer-proxy`）叠静态香港 IP 的写法与两步验收、以及 Gemini 支持地区包含 Hong Kong/Taiwan 的来源。
- 精简 `Ruleset/AI.list`：删除 8 条与上游 ACL4SSR `AI.list` / `OpenAi.list` 重合或更窄的规则，规则 17 条→9 条、文件 21 行→17 行（含新增的 4 行头部说明），行为不变。

### 修复

## [0.1.0] - 2026-12-04

### 新增

- 接入全局工程规则管理：新增 `AGENTS.md`（项目专属约束与修改边界）、`CHANGELOG.md`（版本账本）与 `scripts/check_rules.py`（INI 与 Ruleset 一致性校验），并通过 `install_release_hooks.py` 安装 `pre-push` / `post-merge` 转发 shim，启用 `rules.repo`、`core.hooksPath`、`push.followTags`。
- 以本提交为基线记录仓库既有形态：`Config/ClashConfig.ini` 的 subconverter INI 配置，`Ruleset/` 下 5 个自有规则集（AI、WorkBuddy、SelfDirect、SelfProxy、ServerProxy），以及 2026-12-04 新增的 WorkBuddy / CodeBuddy 独立分组。
