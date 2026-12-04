# Changelog

## [Unreleased]

### 新增

### 变更

### 修复

## [0.1.0] - 2026-12-04

### 新增

- 接入全局工程规则管理：新增 `AGENTS.md`（项目专属约束与修改边界）、`CHANGELOG.md`（版本账本）与 `scripts/check_rules.py`（INI 与 Ruleset 一致性校验），并通过 `install_release_hooks.py` 安装 `pre-push` / `post-merge` 转发 shim，启用 `rules.repo`、`core.hooksPath`、`push.followTags`。
- 以本提交为基线记录仓库既有形态：`Config/ClashConfig.ini` 的 subconverter INI 配置，`Ruleset/` 下 5 个自有规则集（AI、WorkBuddy、SelfDirect、SelfProxy、ServerProxy），以及 2026-12-04 新增的 WorkBuddy / CodeBuddy 独立分组。
