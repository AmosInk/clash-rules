# clash-rules 项目工程协作规则

本文件只写 Agent 无法从仓库内容推导的项目专属约束；通用工程规则由全局入口提供。

## 项目信息

- 项目名称：clash-rules
- 项目用途：个人 Clash 订阅的分流规则源，由 subconverter 依据 INI 配置生成最终订阅。
- 当前维护阶段：长期维护，按需增删规则，低频改动。

## 项目目标与领域背景

- 长期目标：用可读、可追溯、可版本化的规则文件替代在客户端里手改配置。
- 关键概念：
  - `Config/ClashConfig.ini` 是 subconverter 的 INI。`[custom]` 段的 `ruleset=<分组名>,<规则集 URL>` 是规则标志位，`custom_proxy_group=<分组名>` + 反引号分隔的选项是分组标志位。
  - `Ruleset/*.list` 是本仓库自有的规则集，每行一条 Clash 规则，`#` 开头为注释。
  - 规则按 `ruleset` 行在 INI 中的先后顺序匹配，先命中者生效。

## 项目特殊约束

- `Ruleset/*.list` 里的分组名与 `Config/ClashConfig.ini` 里 `custom_proxy_group` 的分组名必须逐字符一致（含 emoji 与空格），否则该分组会被丢弃。
- 反引号是 INI 的分组选项分隔符，不得在 `custom_proxy_group` 行内随意增删。
- 同一匹配值不得同时出现在两个自有规则集里：先命中的 `ruleset` 会吞掉后者，造成规则看起来不生效。
- 不收录落在 CDN 共享 IP 上的 `IP-CIDR` 规则：本仓库分流的服务多走 EdgeOne / 腾讯云 CDN 共享段，按 IP 匹配会误伤无关站点。
- 规则集 URL 固定使用 `refs/heads/main` 分支，改动只有推送后客户端才能取到。

## 修改边界

| 路径/模块 | 允许的修改 | 限制或确认要求 |
|---|---|---|
| `Config/ClashConfig.ini` | 增删 `ruleset` / `custom_proxy_group` 行 | 改分组名时规则标志位与分组标志位必须同步改；新增分组要能被上层分组选中 |
| `Ruleset/*.list` | 增删规则行 | 新域名须有 DNS 或证书证据，文件头注释写明依据与排除项 |
| 远程规则集（ACL4SSR、blackmatrix7） | 只读引用 | 不复制进本仓库，避免与上游漂移 |

## 项目专属工作方式

- 模块 → 命令：任何改动 `Config/` 或 `Ruleset/` 的变更，交付前必须跑
  `python3 scripts/check_rules.py`，退出码 0（`PASS`）才算通过。
- 改完必须推送 `main`：订阅 URL 指向 `refs/heads/main`，不推送等于没生效。
- 生成物：本仓库没有代码生成物，`Config/` 与 `Ruleset/` 均为手改源文件。

## 发版接入

每个 clone 进入先自检（`--check` 只读）：

`python3 /home/amos/coding/engineering-rules/scripts/install_release_hooks.py --check --target .`

退出 0 即已接入；非 0 先加 `--dry-run` 看计划，再去掉 `--check` 执行安装。换机器或重新 clone 后重跑。

## 权威文档索引

- 订阅生成器：subconverter（外部项目，本仓库只提供 INI 与规则集）
- 上游规则集：`ACL4SSR/ACL4SSR`、`blackmatrix7/ios_rule_script`
- 校验脚本：`scripts/check_rules.py`
- 网络排查与推荐配置：`docs/network-notes.md`、`docs/recommended-config.md`
