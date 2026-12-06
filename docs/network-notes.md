# 网络排查笔记

> **这份文档解决什么问题**：当「某个站点说我在国内」「某域名打不开」「怀疑 IPv6 泄漏」这类现象出现时，给出一个可复现的分层排查顺序，避免把出口 IP、DNS、分流、IPv6 四件事混在一起猜。
> 本文记录的是 2026-12-07 在本机局域网的真实排查过程，四类案例全部来自当次观测；未观测到的结论一律标注「未验证」。
> 配置侧的修法集中在 [`docs/recommended-config.md`](recommended-config.md)，本文只负责「怎么定位」。

## 环境与拓扑

两台设备都在 `10.0.0.0/24`，`.99` 的默认路由指向 `.1`。

| 地址 | 系统 | 角色 | 代理相关 |
|---|---|---|---|
| `10.0.0.1` | ImmortalWrt 24.10.4 | 主路由，负责 DHCP 与客户端 DNS | **不跑 Clash** |
| `10.0.0.99` | ImmortalWrt 25.12.2 | 局域网内跑 OpenClash 的代理机 | mixed-port `7893` / redir `7892` / tproxy `7895` / clash DNS `7874` |

`.99` **不是网关**。它只是局域网里一台开了 OpenClash 的机器，自身出网走 `.1`。

**结论：只有显式把代理、网关或 DNS 指到 `.99` 的客户端才会被 Clash 接管。** 其余客户端（例如只从 `.1` 拿 DHCP 与 DNS 的设备）既不经过 Clash，也不会受本文的 fake-ip、分流结果影响。排查前先确认「这台客户端到底有没有被接管」，否则后面每一层都在看错的对象。

确认方式（在怀疑的客户端上跑）：

```sh
# 看默认网关与 DNS 是不是 .99
ip route | head -3
cat /etc/resolv.conf
# 看 7893 是否通（通了说明这台机器能连上代理机）
nc -vz 10.0.0.99 7893
```

## 三层证据法

把「我在哪」拆成三个互相独立的层，每层各自取证。**核心规则：A/B/C 三层各取自证，不能拿 B 正常就推断 C 正常。**

| 层 | 问题 | 取证人 | 命令 / 位置 |
|---|---|---|---|
| A 解析层 | 域名被解析成什么 | 路由 / Clash 的 DNS | `dig <域名> @10.0.0.99`（Clash 视角）与 `@10.0.0.1`（ISP 解析器视角）对照 |
| B 连接层 | 这条连接的出口 IP 是谁 | 第三方回显 | `https://www.cloudflare.com/cdn-cgi/trace` 看 `ip=` / `loc=`；`https://ipinfo.io/ip` |
| C 站点层 | 目标站点自己看到的是谁 | 站点自己的报错页 | 例如 Google 的 `/sorry/index` 页会直接印出 `IP 地址：x.x.x.x` |

```sh
# 层 A：同一域名分别问两台设备
dig +short www.google.com @10.0.0.1
dig +short www.google.com @10.0.0.99

# 层 B：出口 IP 与 Cloudflare 判定的地区
curl -s https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(ip|loc|warp)='
curl -s https://ipinfo.io/ip

# 层 C：以站点自己印出的 IP 为准，例如在浏览器打开
#   https://www.google.com/search?q=test   -> 触发 /sorry/index 时页面会写「IP 地址：...」
```

为什么不能只看 B：B 回显的是「这一条 HTTPS 连接」的出口，可能走的是代理节点、也可能是直连；而站点可能因为别的会话、别的协议族（IPv6）、别的 anycast 落点给出完全不同的判断。C 层看到的是站点真实的判定，A 层看到的是域名被导向哪里——三者不一致时，不一致本身就是线索。

## 案例库

每条按「症状 → 定位命令 → 原因 → 修法」写。

### 案例 1：Google 判我在中国大陆（IPv6 方向）

**症状**：Google 侧把访问判成中国大陆，怀疑 IPv6 直连泄漏。

**定位命令**：

```sh
# 本机有没有可用 IPv6、Cloudflare 怎么判
curl -6 -s https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(ip|loc)='
# Google 的 IPv6 是否可达（443）
nc -6 -vz -w 5 2001:4860:482a:7700:: 443
# 对照：Cloudflare 的 IPv6 是否可达
nc -6 -vz -w 5 2606:4700:4700::1111 443
```

**观测**：本机确实有可用的国内 IPv6（`2408:8256:...` 段），Cloudflare 对该 IPv6 判 `loc=CN`；但 Google 的 IPv6 从该线路**不可达**——`nc -6` 到 `2001:4860:482a:7700::` 的 443 超时，而同一时刻 Cloudflare 的 IPv6 连接成功。

**原因**：Google 的 IPv6 前缀在这条国内线路上不通，所以不存在「用 IPv6 直连 Google 并暴露归属」这条路径。**结论：不是 IPv6 泄漏。** 判成中国大陆的直接原因不在 IPv6，而在当次连接的出口 IP（见案例 4）。

**修法**：IPv6 方向无需处理。地区问题按案例 4 处理——换掉 `📢 谷歌` 分组里正在用的节点。

### 案例 2：AAAA 直连泄漏风险

**症状**：走代理的域名如果解析出真实 AAAA，浏览器会优先用 IPv6 直连，这条连接不过 Clash，直接暴露归属；表现为「代理明明生效，某站点却仍看到本地地址」。

**定位命令**：

```sh
# 名单内域名不应返回 AAAA
dig +short AAAA workbuddy.ai @10.0.0.1
# 名单外域名应正常返回 AAAA（证明只拦了该拦的）
dig +short AAAA ipv6.icanhazip.com @10.0.0.1
```

**原因**：Clash 的 redir / HTTP 代理只接管 IPv4，IPv6 走本地直连；因此「走代理的域名集合」必须与「禁 AAAA 的域名集合」对齐。名单从分流规则本身生成，正是为了保持这个对齐。

**修法**：见 [`docs/recommended-config.md`](recommended-config.md) 的「AAAA 过滤」一节——生成命令、两台设备的部署步骤、三条验证与回滚都写在那里，本文不重复。也可以用 `scripts/deploy_aaaa.sh` 一次完成生成、下发与自检。

### 案例 3：DNS 投毒与泄漏

**症状**：`www.google.com.hk` 解析到一个 Facebook 网段的地址，`www.google.com` 解析到一个 X/Twitter 网段的地址；浏览器能打开但地区/内容不对。

**定位命令**：

```sh
# ISP 解析器视角（主路由 .1）
dig +short www.google.com.hk @10.0.0.1
dig +short www.google.com @10.0.0.1
# 公共 DNS 对照（8.8.8.8 或 https://dns.google/resolve?name=<域名>&type=A）
dig +short www.google.com @8.8.8.8
# 修复后 Clash 视角（.99）
dig +short www.google.com @10.0.0.99
```

**观测**：

| 查询 | 结果 | 判读 |
|---|---|---|
| `dig www.google.com.hk @10.0.0.1` | `31.13.73.9` | Facebook 网段，投毒 |
| `dig www.google.com @10.0.0.1` | `104.244.42.197` | X/Twitter 网段，投毒 |
| 公共 DNS 对照（8.8.8.8 / dns.google） | `142.251.10.94` | Google 真实地址 |
| 修复后 `@10.0.0.99` | `198.18.x` | fake-ip，说明已由 Clash DNS 接管 |

**原因**：Clash 的 `nameserver` 里只有国内解析器，且 `respect-rules: false`——节点域名和普通域名都走被污染的解析路径，既拿到投毒结果，也构成 DNS 泄漏。

**修法**：`nameserver` 同时放国内解析器与远程 DoH，`proxy-server-nameserver` 用远程 DoH，并打开 `respect-rules: true`；具体片段与「改完必须保存并应用 + 重启」的验收方式见 [`docs/recommended-config.md`](recommended-config.md)。

### 案例 4：Google 显示「重庆」「深圳」且弹「异常流量」验证码

**症状**：Google 搜索结果页显示的位置是重庆或深圳，随后弹「异常流量」验证码；怀疑分流或 DNS 出错。

**定位命令**：

```sh
# 1) 站点层：页面自报的 IP（/sorry/index 页会直接印出「IP 地址：x.x.x.x」）
# 2) 连接层：同会话的出口与地区
curl -s https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(ip|loc|warp)='
# 3) 这个 IP 归谁
curl -s https://ipinfo.io/104.28.254.47
```

**观测**：Google 页面自报 `IP 地址：104.28.254.47`；该 IP 经查为 `AS13335 Cloudflare, Inc.`、`isp = Cloudflare Warp`，地理库判 SG。

**原因**：`📢 谷歌` 分组当次选中的是走 Cloudflare WARP 出网的节点。WARP 是共享出口，两个后果叠加：① 该出口被 Google 风控，直接弹「异常流量」验证码；② Google 对 WARP 的 anycast IP 地理标注不稳定，同一出口可以被判成不同城市/地区。**与分流规则和 DNS 都无关**——解析和分流都按预期工作，问题在出口节点的性质。

**修法**：把 `📢 谷歌` 分组固定到普通直连 VPS 节点（家宽或机房 IP），WARP 只留给需要它的流媒体解锁分组。识别方法与分组建议见 [`docs/recommended-config.md`](recommended-config.md) 的「节点选择建议」。

## 判读表

按症状查「先看哪一层」，避免一上来就改配置。

| 症状 | 先查 | 再看 | 常见结论 |
|---|---|---|---|
| 站点说我在国内 / 地区不对 | 层 C：站点自报 IP | 层 B：同会话 `trace` 的 `ip=` / `loc=` | 出口节点性质（共享出口 / WARP / 地区标注） |
| 弹「异常流量」验证码、reCAPTCHA 反复失败 | 层 C 自报 IP 的 ASN | 分组里选中的节点名 | 共享出口被风控，换节点而不是改规则 |
| 某域名打不开 / 疑似被劫持 | 层 A：`@10.0.0.1` 与 `@10.0.0.99` 解析结果对比 | 权威 DNS 对照 | 解析结果落在无关网段 = 投毒；`.99` 返回 `198.18.x` = 已由 Clash 接管 |
| 解析结果只有部分域名异常 | 层 A：先分「名单内 / 名单外」 | 客户端是否自带 DoH/DoT | 客户端绕过路由解析，需封 DoT/DoH |
| 代理生效但站点仍看到本地地址 | 层 A：`dig +short AAAA <域名>` | 客户端是否有 IPv6 直连能力 | AAAA 泄漏，按 AAAA 过滤处理 |
| 怀疑 IPv6 泄漏 | 名单内域名应返回 `::` | 直连目标的 IPv6 是否可达 | 不可达则排除该方向（案例 1） |
| 只有某台客户端异常 | 该客户端是否真被接管（网关/DNS/代理指向） | 其余客户端对照 | 未被接管的客户端根本不经过 Clash |
| 大面积站点同时异常 | 层 B：`trace` 的 `ip=` / `loc=` / `warp=` | `.99` 的 OpenClash 运行状态 | 出口整体变化，而非单条规则 |

## 本次排查结论（2026-12-07）

- **分流正确**：域名按预期落到对应分组，未发现规则顺序或分组名不一致导致的问题。
- **AAAA 过滤已部署**：名单由分流规则生成并下发到两台设备的 dnsmasq。
- **DNS 泄漏已修**：`.99` 侧已改为远程 DoH + `respect-rules: true`，解析返回 `198.18.x`（fake-ip）。
- **地区问题定位为 WARP 节点**：Google 判国内/显示重庆深圳、弹验证码，根因是 `📢 谷歌` 分组选中了 WARP 出网节点；IPv6 方向已排除，与分流和 DNS 无关。

遗留（未验证项）：客户端自带 DoH/DoT 的绕过路径是否已全部封堵，本次未做全量验证；`🐟 漏网之鱼` 的 FINAL 域名无法枚举，属已知缺口。
