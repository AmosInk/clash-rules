# 推荐配置

> **这份文档解决什么问题**：把「DNS 怎么配、AAAA 怎么拦、节点怎么选、运维注意什么」收敛成可直接抄的片段与命令，避免每次换设备都从零试错。
> 每条配置都标注了「为什么」和「怎么验证」；本文只记录已知有效值，未实测的部分标「未验证」。
> 定位过程与判读方法在 [`docs/network-notes.md`](network-notes.md)，本文只给结论与操作。

## 分流结构

规则源的形态是 subconverter 的 INI，`Config/ClashConfig.ini` 的 `[custom]` 段里两类标志位：

- **规则标志位**：`ruleset=<分组名>,<规则集 URL>`，本仓库当前 50 条（`grep -c '^ruleset=' Config/ClashConfig.ini` 实测）。
- **分组标志位**：`custom_proxy_group=<分组名>` 加反引号分隔的选项，本仓库当前 45 条（`grep -c '^custom_proxy_group='` 实测）。
- 规则按 `ruleset` 行在文件中出现的先后顺序匹配，**先命中者生效**；分组名必须与规则标志位逐字符一致（含 emoji 与空格）。

正文不在这里重复：字段含义、加规则与加分组的步骤见 [`README.md`](../README.md)，项目专属约束与修改边界见 [`AGENTS.md`](../AGENTS.md)。

## DNS（mihomo / OpenClash）推荐

要点：`respect-rules: true`、`nameserver` 国内 + 远程 DoH 并存、节点域名用远程 DoH 单独解析、fake-ip 保持开启。

```yaml
dns:
  enable: true
  enhanced-mode: fake-ip
  fake-ip-range: 198.18.0.1/16
  respect-rules: true
  nameserver:
    - 10.0.0.1                    # 主路由 / ISP 解析器：保证国内域名就近解析
    - 223.5.5.5                   # 国内公共解析器兜底
    - https://1.1.1.1/dns-query    # 远程 DoH：绕开本地投毒
  proxy-server-nameserver:
    - https://1.1.1.1/dns-query    # 节点域名只走远程 DoH，防污染
```

为什么这几项是硬要求：

- `respect-rules: true`：让 DNS 查询本身遵循分流规则。关掉时所有查询走同一条 `nameserver` 路径，既会被投毒，也构成 DNS 泄漏（案例 3 的直接原因）。
- `nameserver` 同时含 `10.0.0.1` / `223.5.5.5` 与 `https://1.1.1.1/dns-query`：国内域名就近拿到正确结果，境外域名有可信解析路径。
- `proxy-server-nameserver` 用远程 DoH：节点服务器域名一旦被投毒，整条代理链路就废了；这一项与 `nameserver` 分开配置正是为此。
- fake-ip 保持开启（`198.18.0.1/16`）：域名解析结果落在 `198.18.x` 即表示已由 Clash 接管，是排查时的有效信号（`dig +short www.google.com @10.0.0.99` 返回 `198.18.x`）。

⚠️ **OpenClash UI 的「服务器地址」栏不要再写 `https://`**。协议由「服务器类型」下拉决定，地址栏只填主机名；重复写协议会让生成配置出现 `https://https://...` 的坏条目。

⚠️ **改完必须「保存并应用」再重启 OpenClash**，并以实际产物为准，不要只看界面复选框：

```sh
# 1) UCI 层是否真的写进去了
uci get openclash.config.enable_respect_rules
# 2) 生成配置里是否真的有 respect-rules: true
grep -n 'respect-rules' /etc/openclash/1.yaml
```

两处都一致才算生效；只改 UI 不点「保存并应用」时，UCI 与生成配置都还是旧值。

## AAAA 过滤（防 IPv6 直连泄漏）

目标：让「走代理的域名集合」与「禁 AAAA 的域名集合」对齐，域名不会因为解析出真实 AAAA 而经本地 IPv6 直连暴露归属。

### 生成

```sh
python3 scripts/gen_aaaa_filter.py --format dnsmasq --out /tmp/aaaa-block.conf
```

本次实测产物规模：**16 个代理分组 / 24 个规则集 URL / 7836 条域名 / 54 个关键字 / 7891 行**。

脚本按「分组首选项是否落到 `DIRECT`/`REJECT`」判定该分组是否参与过滤，沿首选项链传递解析（例如 `📺 哔哩哔哩` → `🎯 全球直连` → `DIRECT`，故 B 站不受影响）；`🐟 漏网之鱼` 因目标无法枚举而排除。任一条规则集抓取失败时脚本以退出码 2 结束，不产出半份名单。

### 部署

多台设备可用脚本一次完成「生成 → 下发 → 重启 → 自检 → 失败回滚」：

```sh
AAAA_HOSTS="owrt-home owrt-proxy" ./scripts/deploy_aaaa.sh          # 下发
./scripts/deploy_aaaa.sh --dry-run owrt-home                         # 只看计划
```

脚本以 `AAAA_HOSTS` 或命令行参数给出 ssh 目标，不与本机拓扑强绑定；名单路径与 confdir 可用 `AAAA_CONF` / `AAAA_CONFDIR` 覆盖。任一台自检不通过（AAAA 未返回 `::` 或 A 记录为空）时会自动恢复该台的旧名单与旧 confdir。

手工部署（不使用脚本）时：

把生成的文件放到**两台设备**（`10.0.0.1` 与 `10.0.0.99`）的 `/etc/dnsmasq.d/aaaa-block.conf`，然后：

```sh
uci set dhcp.@dnsmasq[0].confdir='/etc/dnsmasq.d'
uci commit dhcp
/etc/init.d/dnsmasq restart
```

### 验证三条

```sh
# ① 名单内域名：AAAA 应被压成 ::
dig +short AAAA workbuddy.ai @10.0.0.1

# ② 名单外域名：AAAA 应返回真实地址（说明只拦了该拦的）
dig +short AAAA ipv6.icanhazip.com @10.0.0.1

# ③ 名单内域名的 A 记录必须正常（不能顺手把 IPv4 也拦掉）
dig +short A workbuddy.ai @10.0.0.1
```

判定：①输出 `::`、②输出真实 IPv6、③输出正常 A 记录，三条同时满足才算部署成功；把 `@10.0.0.1` 换成 `@10.0.0.99` 再跑一遍，两台设备各自取证。

### 已知缺口

1. **54 个 `DOMAIN-KEYWORD` 无法用 dnsmasq 格式表达**：脚本在生成文件尾部以注释形式列出（`# keyword: ...`），需要按关键字语义手工处理或改用支持 keyword 的格式（mosdns / adguard）。
2. **`🐟 漏网之鱼` 的 FINAL 域名无法枚举**：该分组兜底所有未命中域名，名单覆盖不到，属结构性缺口。
3. **客户端自带 DoH/DoT 会绕过路由解析**：这类客户端自己直连加密 DNS，路由侧的 AAAA 过滤对它无效——只能在路由上封（见「安全与运维」）。

### 回滚

```sh
rm -f /etc/dnsmasq.d/aaaa-block.conf
uci delete dhcp.@dnsmasq[0].confdir
uci commit dhcp
/etc/init.d/dnsmasq restart
```

回滚后 `dig +short AAAA <名单内域名>` 会恢复返回真实地址，属预期行为。

## 节点选择建议

结论：**WARP / Cloudflare（AS13335）节点不要用于 Google 搜索、Gemini、reCAPTCHA。**

原因是共享出口的两个后果叠加：该出口被 Google 风控直接弹「异常流量」验证码；Google 对 WARP 的 anycast IP 地理标注不稳定，同一出口可能被判成不同城市（本次实测被判成重庆、深圳，而地理库标注为 SG）。这与分流规则和 DNS 都无关。

### 识别方法

- 切到该节点后，浏览器打开 `https://ipinfo.io/ASN`，看是否 `AS13335 Cloudflare, Inc.`；`https://ipinfo.io/<ip>` 里的 `isp` 字段出现 `Cloudflare Warp` 即是 WARP 出口。
- 看节点名是否含 `WARP` / `CF` / `Cloudflare` / `CDN` 之类字样。

### 分组建议

| 用途 | 建议节点 |
|---|---|
| Google / 搜索类分组（`📢 谷歌`） | 固定到普通直连 VPS 节点（家宽或机房 IP），不要用 WARP |
| 流媒体解锁类需求 | 单独分组使用 WARP，与 Google 分组分开，互不牵连 |

把两类需求放进同一个分组，就会出现「换了解锁节点、搜索开始弹验证码」的来回拉扯。

### 实测：香港出口也可能被 Google 判成中国

同一个香港 IDC 段（`AS140042 Zhipinshang (Hongkong)`）内的不同 IP，公共 GeoIP 库全部判 HK，但 Google 给出的地区是中国城市：

| Google 报的 IP | 公共库（ipinfo / db-ip / 国内 vore 库） | Google 报的地区 |
|---|---|---|
| `103.147.200.11` | Hong Kong（Mong Kok） | 深圳 |
| `103.147.200.18` | Hong Kong（Mong Kok） | 广州 |
| `104.28.254.47`（Cloudflare WARP） | Singapore（AS13335） | 重庆 |

判据：**站点自己报出的 IP 才是真相**，公共库说 HK 不代表 Google 认 HK。查法：触发一次 `https://gemini.google.com/app` 的验证页（或 `https://www.google.com/sorry`），页面上的 `IP 地址：x.x.x.x` 就是 Google 的视角；再用 `ipinfo.io/<这个 IP>` 看它的 ASN 与归属，两边不一致时以 Google 为准。

同类现象的原因不是分流也不是 DNS：Google 的地理判断由 TCP 源 IP 决定，而它对小型 IDC 段的自有库与公开库可以完全不同。

### 出口 IP 的挑选优先级

1. **电信级 ISP 段**（例如 HiNet `AS3462`）或**大厂云**（AWS / 阿里云 / 腾讯云的香港区）——Google 的地理判断稳定；
2. **独享、无滥用历史**的静态 IP；
3. 避开：小 IDC 的香港段（尤其节点名带「中转 / 直连 / 家宽」字样的）、Cloudflare WARP / `AS13335`——后者除了地理乱跳，还会稳定触发「异常流量」验证码。

### 在代理之后再叠一层静态香港 IP

机场节点的出口被 Google 判成中国时，可以把最终出口换成自己的静态香港 IP。这个方案成立需要两个前提：**Google 按最后一跳的源 IP 判地理**，以及**该 IP 声誉干净**（独享、未被滥用）。两条同时成立才会既纠正地区又消掉验证码。

mihomo 的链式代理写法（`dialer-proxy` 让第一跳经机场节点拨号，最终出口是静态 IP；静态 IP 可直连时也可以不写这一项）：

```yaml
proxies:
  - name: "HK-Static"
    type: vmess                  # 或 ss / trojan
    server: <静态香港 IP>
    port: 443
    uuid: <占位，按你的协议替换>
    dialer-proxy: "机场节点"      # 可选：静态 IP 直连不通时经机场节点中转
```

然后把 `📢 谷歌` 分组指向 `HK-Static`。

验收两步：

```sh
# 1) 先看这个静态 IP 在公共库里的归属与 ASN
curl -s https://ipinfo.io/<静态香港 IP>/json
# 2) 再触发一次 https://gemini.google.com/app 的验证页，读页面上的「IP 地址：」
```

若 `ipinfo` 判 HK 而 Google 仍报中国城市，说明该 IP 所在段也被 Google 判 CN，只能换段；若 Google 报 HK 且不再弹验证码，说明换出口成功。

⚠️ 不是所有「静态 IP」都干净：住宅代理池、被大量代理用户共用过的段，反而更容易触发验证码。

### Gemini 的地区可用性

Google 官方的「Gemini 应用支持的国家和地区」列表当前**包含 Hong Kong 与 Taiwan**（来源：`https://support.google.com/gemini/answer/13575153`，抓取于 2026-12-07）。因此用香港出口访问 Gemini 本身不违反地区限制；被拦时优先怀疑 IP 声誉与地理误判，而不是地区不可用。

### 购买某地区的 Gemini 套餐

套餐与价格按地区不同（例如香港与台湾是两套价格与配额）。要买到某个地区的套餐，下面三件事必须同时成立，缺一项就会看到别的地区价格或直接买不了：

| 条件 | 由谁决定 | 说明 |
|---|---|---|
| ① IP 被 **Google 判为该地区** | 出口 IP | 不是「IP 注册地在该地区」，而是 Google 自己在 `/sorry` 页印出的那个 IP 被判到该地区 |
| ② Google Payments 资料国家是该地区 | 账号的 payments profile | **一旦填了法定地址就不能改**，只能新建 profile；每个国家只能有一个 |
| ③ 支付方式可用于该地区 | 卡与账单地址 | 通常要求发卡行与账单地址在该地区 |

②③ 的依据是 Google 官方说明："Once you've added a legal address, you can't change your home country. If you move to a new country, you'll need to create a new profile. You can only create one payments profile per country."（`https://support.google.com/payments/answer/6220310`，抓取于 2026-12-07）

#### 零成本诊断

挂着目标地区的节点，打开 `https://one.google.com/about/plans`，看币种：

| 显示 | 含义 | 下一步 |
|---|---|---|
| 该地区币种（如香港为 `HKD`）且有对应套餐 | IP 层已通过 | 去确认付款资料国家与支付方式 |
| 别的地区币种 | 走的是那个地区的 profile，或 IP 未生效 | 先查 IP 层 |
| 人民币 / 提示不可用 | IP 被判成中国 | 换出口 IP |

配合 `https://gemini.google.com/app` 的验证页读 `IP 地址：`，再用 `ipinfo.io/<该 IP>` 对照，就能同时确认「Google 眼里的 IP 归属」与「币种地区」。

#### 出口 IP 方案对照

| 方案 | 被 Google 判为目标地区的概率 | 购买时风控 | 成本 |
|---|---|---|---|
| 大厂云在目标地区的机房（AWS / GCP / 阿里云 / 腾讯云）自建 | 高 | 中等，可能要求额外验证 | 低 |
| 独享住宅 / 家宽 IP | 最高 | 最低 | 高 |
| 机场的「原生 IP / 独享 IP」增值项 | 看具体 IP | 看共享度 | 最省事 |
| 机场共享 IDC 段（本次实测的 `AS140042`） | 低，已被判成中国 | 高，连续触发验证码 | — |
| Cloudflare WARP | 低 | 极高 | — |

「原生 IP」只说明注册地，不等于 Google 认它；唯一可信的判据仍是 `/sorry` 页上 Google 自报的 IP 与其地区。

#### 购买顺序

1. 先验 IP 层：`one.google.com/about/plans` 显示目标地区币种，且 Gemini 不弹验证码；
2. 再验支付层：payments profile 国家是目标地区，支付方式可被该地区接受；不符时新建 profile（旧的不要动）；
3. 最后购买：无痕窗口、固定节点，全程不要切换节点——付款过程中 IP 跳变容易触发订单审核或取消；
4. 订阅生效后，日常使用对地区的要求通常宽松（Gemini 官方支持地区列表包含 Hong Kong 与 Taiwan）。

付款资料国家不是目标地区时，**换再多 IP 也买不到该地区套餐**；反过来，profile 正确但 IP 被判错地区时，常见表现是能进购买页但价格或可用性异常。

## 安全与运维

- **Clash API `secret` 出现在日志或配置输出里时应立即轮换**，并检查轮换后的配置已生效。本文档不记录任何 secret 值，排查时也不要把它贴进工单或聊天记录。
- **在路由上封掉对外 DoT（TCP 853）与常见 DoH 域名**，防止客户端自带加密 DNS 绕过路由解析；否则 AAAA 过滤对这类客户端失效（已知缺口 3）。
- **改规则后必须跑校验**，退出码 0（`PASS`）才算通过：

  ```sh
  python3 scripts/check_rules.py
  ```

- **部署 AAAA 名单后按三条验证取证**（见上一节），两台设备各跑一遍；只验证一台等于只取了一半证据。
- 订阅类 URL 指向 `refs/heads/main`，**不推送等于没生效**。
- 换设备或重新 clone 后先跑发版钩子自检：

  ```sh
  python3 /home/amos/coding/engineering-rules/scripts/install_release_hooks.py --check --target .
  ```
