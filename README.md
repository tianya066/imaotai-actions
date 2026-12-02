# i茅台自动预约（GitHub Actions 版）

基于最新版 i茅台 App **1.9.20（versionCode 10920）** 重写的自动预约脚本，参考并优化了：

- [AkenClub/ken-iMoutai-Script](https://github.com/AkenClub/ken-iMoutai-Script)（青龙多脚本方案）
- [397179459/iMaoTai-reserve](https://github.com/397179459/iMaoTai-reserve)（GitHub Actions 方案）

无需服务器，Fork 后配置 Secrets 即可每天自动运行。

APK 侧核对记录见 [docs/apk-analysis.md](docs/apk-analysis.md)：本地包 `com.moutai.mall` 为 **1.9.20（versionCode 10920）**，与 App Store 当前版本一致；预约窗口与支付时限已按 App 内 `reservationPolicy` 文案修正。

## 功能

- 每日 9:00 自动预约，脚本内部等待到点，规避 GitHub Actions 定时任务延迟
- 多账号支持，账号配置 JSON 化
- 门店智能选择：`SMART`（有货最近） / `NEAREST`（最近） / `INVENTORY`（出货量最大）
- 门店不可预约时自动换店重试
- 按业务码判断结果（`2000` 成功、`4820` 版本受限），不只看 HTTP 200
- 自动领取耐力值、累计申购 7/14/21/28 天小茅运奖励、7 日连续申购奖励
- 小茅运旅行（9:00-20:00，耐力 ≥100 自动出发）
- 周末欢乐购 / 月末专场 / 生肖专场接口
- 申购结果查询（18:00 后）
- 多通道推送：Server酱、PushPlus、Telegram、Bark、通用 Webhook
- App 版本自动探测（iTunes Lookup API），失败时回退缓存与内置版本

## 相对参考项目的修复

| 问题 | 参考项目 | 本项目 |
| --- | --- | --- |
| 时间戳固定 | `iMaoTai-reserve` 的 `CURRENT_TIME` 在模块加载时固定，长任务会过期 | 每次请求实时生成 `MT-K` 与签名时间戳 |
| 预约窗口 | 旧脚本按 9:00-10:00 判断 | 按 App 内文案改为 **9:00-12:00** |
| 成功判断 | 只判断 HTTP 200 | 判断业务 `code`，区分成功/版本受限/门店不可约 |
| 换店 | 无 | 门店不可预约时自动排除并换店重试 |
| 版本号 | 抓 App Store 页面正则 | iTunes Lookup API + 缓存 + 环境变量覆盖 |
| Token | 无检查 | 启动前解析 JWT `exp`，过期账号直接跳过并提示 |
| 通知 | 仅 Server酱 | 5 种通道 |

## 快速开始

### 1. Fork 仓库

将本项目推送到你自己的 GitHub 仓库（私有仓库也可以，Actions 额度足够）。

### 2. 本地登录获取账号信息

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m imaotai.login --mobile 13800000000
# 输入短信验证码后，会输出一段 JSON
```

> 登录与运行均已接入 `curl_cffi` 的浏览器 TLS 指纹，用于通过 i茅台应用层 WAF。若本机发码返回 `HTTP 480 / code 4010`，通常是发送频率限制或代理出口被风控：等待 60 秒后重试，并确保 **不要走代理**。也可以先在 i茅台 App 内点“获取验证码”，再用：
>
> ```bash
> python -m imaotai.login --mobile 13800000000 --skip-vcode --code 123456
> ```

输出的 JSON 对象如下（多个账号放进数组）：

```json
[
  {
    "label": "主账号",
    "mobile": "13800000000",
    "user_id": "10000001",
    "device_id": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
    "token": "eyJhbGciOi...",
    "cookie": "MT-Token-Wap=...;MT-Device-ID-Wap=...;",
    "mt_version": "1.9.20",
    "province": "贵州省",
    "city": "贵阳市",
    "lat": "26.598",
    "lng": "106.707",
    "shop_id": "AUTO",
    "shop_mode": "SMART",
    "product_ids": []
  }
]
```

### 3. 配置 GitHub Secrets

仓库 **Settings → Secrets and variables → Actions → New repository secret**：

| Secret | 必填 | 说明 |
| --- | --- | --- |
| `IMAOTAI_ACCOUNTS` | ✅ | 上面的账号 JSON 数组（整个数组作为一个字符串） |
| `IMAOTAI_MT_VERSION` | ❌ | 固定 App 版本号，不填自动探测 |
| `SCKEY` | ❌ | Server酱 SendKey |
| `PUSH_PLUS_TOKEN` | ❌ | PushPlus Token |
| `TELEGRAM_BOT_TOKEN` | ❌ | Telegram Bot Token |
| `TELEGRAM_CHAT_ID` | ❌ | Telegram Chat ID |
| `BARK_URL` | ❌ | Bark 推送地址，如 `https://api.day.app/xxxx` |
| `WEBHOOK_URL` | ❌ | 通用 Webhook，POST JSON `{title, content}` |

可选 **Variables**（Settings → Secrets and variables → Actions → Variables）：

| Variable | 默认 | 说明 |
| --- | --- | --- |
| `IMAOTAI_RESERVE_TIME` | `09:00` | 预约开始时间（北京时间） |
| `IMAOTAI_PRODUCT_IDS` | 空 | 默认商品 ID，逗号分隔；账号内配置优先 |
| `IMAOTAI_PROVINCE` / `IMAOTAI_CITY` | 空 | 默认省份/城市 |
| `IMAOTAI_LAT` / `IMAOTAI_LNG` | 空 | 默认经纬度 |
| `IMAOTAI_SHOP_MODE` | `SMART` | 默认选店模式 |
| `IMAOTAI_ENABLE_REWARDS` | `true` | 是否领小茅运奖励 |
| `IMAOTAI_ENABLE_TRAVEL` | `true` | 是否运行旅行任务 |

### 4. 启用 Actions

进入仓库 **Actions** 页，启用 workflow。默认计划：

- `55 0 * * *`（北京时间 08:55）→ 启动并等待 09:00 预约
- `10 10 * * *`（北京时间 18:10）→ 查询当日申购结果

也可以手动触发并选择 `mode`：`all` / `reserve` / `rewards` / `travel` / `special` / `query` / `check`。

> **Runner 说明**：i茅台 `app.moutai519.com.cn` / `h5.moutai519.com.cn` 对 GitHub 云机房出口 IP 返回
> `HTTP 429`，因此本仓库默认使用标签为 `self-hosted, Windows, X64, imaotai` 的本地 runner。
> 在本机以管理员权限安装一次 runner 服务后，定时任务会使用本机网络执行：
>
> ```powershell
> gh api -X POST repos/tianya066/imaotai-actions/actions/runners/registration-token --jq .token
> # 下载 actions-runner-win-x64 并解压到 D:\actions-runner，之后：
> .\config.cmd --unattended --url https://github.com/tianya066/imaotai-actions `
>   --token <TOKEN> --name imaotai-local `
>   --labels self-hosted,Windows,X64,imaotai --work D:\My_toolbox\imaotai\runner-work --runasservice
> ```
>
> 如果改用 GitHub 云 runner，需要在 Secrets 配置 `IMAOTAI_PROXY`（支持 `http://` / `socks5h://`），
> 指向能访问 i茅台的大陆出口代理；否则接口会返回 429。

## 账号字段说明

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `mobile` | ✅ | 手机号 |
| `user_id` | ✅ | 登录返回的 userId |
| `device_id` | ✅ | 设备 ID，登录时生成，保持稳定 |
| `token` | ✅ | 登录返回的 token |
| `cookie` | ❌ | 登录返回的 cookie；缺省用 token 构造游戏侧 Cookie |
| `mt_version` | ❌ | 账号级版本号覆盖 |
| `province` / `city` | `shop_id=AUTO` 时必填 | 省份/城市全称 |
| `lat` / `lng` | `shop_id=AUTO` 且模式为 `SMART`/`NEAREST` 时必填 | 纬度/经度 |
| `shop_id` | ❌ | 固定门店 ID；`AUTO` 自动选店 |
| `shop_mode` | ❌ | `SMART` / `NEAREST` / `INVENTORY` |
| `product_ids` | ❌ | 商品 ID 数组；空则预约当日场次全部商品 |
| `mt_r` / `mt_sn` | ❌ | 查询结果接口的额外请求头 |
| `extra_headers` | ❌ | 自定义请求头对象 |

也兼容青龙脚本的 `KEN_IMAOTAI_ENV` 格式：

```
手机号$USER_ID$DEVICE_ID$MT_VERSION$['10941','10056']$AUTO^SMART^贵州省^贵阳市$26.598$106.707$TOKEN$COOKIE
```

多账号用 `&` 连接。

## 本地运行

```bash
cp config.example.json config.json   # 填入真实账号
python -m imaotai --mode check       # 检查账号
python -m imaotai --mode reserve --dry-run
python -m imaotai --mode all
```

也可以用环境变量 `IMAOTAI_ACCOUNTS`（JSON 字符串）或 `.env` 文件。

## 目录结构

```
imaotai-actions/
├── .github/workflows/imaotai.yml   # GitHub Actions
├── imaotai/
│   ├── __main__.py                 # python -m imaotai
│   ├── main.py                     # 业务流程编排
│   ├── client.py                   # i茅台 API 客户端
│   ├── config.py                   # 配置加载
│   ├── constants.py                # 接口常量
│   ├── crypto.py                   # AES / MD5 / JWT
│   ├── login.py                    # 本地登录辅助
│   ├── models.py                   # 账号与结果模型
│   ├── notify.py                   # 推送
│   └── version.py                  # 版本探测
├── tests/
├── config.example.json
└── requirements.txt
```

## 常见问题

**Q：返回 `code=4820` 版本受限？**

App 已更新而脚本版本号过期。项目默认自动从 iTunes 探测最新版本；仍失败时在 Secrets 设置 `IMAOTAI_MT_VERSION` 为 App Store 当前版本（本项目基线为 `1.9.20`）。

**Q：`sessionId=0` 或场次为空？**

说明当天场次未开放或不在预约时段。脚本只在 9:00-12:00 窗口内执行预约，启动后会轮询等待场次刷新。

**Q：Token 多久失效？**

Token 为 JWT，一般有效期数天。脚本启动时会解析 `exp`，过期账号会被跳过并在推送中提示，重新执行 `python -m imaotai.login` 更新即可。

**Q：GitHub Actions 定时不准？**

GitHub 免费套餐的 schedule 常见延迟 5-15 分钟。工作流特意设置为 08:55 启动，脚本内部等到 09:00 再请求；即使延迟到 09:10 启动，仍在 9:00-12:00 窗口内。

**Q：会重复预约吗？**

同一账号同一商品当天重复提交会被服务端拒绝或返回已申购提示；工作流使用 `concurrency` 串行化，避免并发运行。
