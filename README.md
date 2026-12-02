# i茅台自动预约（GitHub Actions 版）

基于最新版 i茅台 App **1.9.20（versionCode 10920）** 重写的自动预约脚本，参考并优化了：

- [AkenClub/ken-iMoutai-Script](https://github.com/AkenClub/ken-iMoutai-Script)（青龙多脚本方案）
- [397179459/iMaoTai-reserve](https://github.com/397179459/iMaoTai-reserve)（GitHub Actions 方案）

无需服务器，Fork 后配置 Secrets 即可每天自动运行。

APK 侧核对记录见 [docs/apk-analysis.md](docs/apk-analysis.md)：本地包 `com.moutai.mall` 为 **1.9.20（versionCode 10920）**，与 App Store 当前版本一致；预约窗口与支付时限已按 App 内 `reservationPolicy` 文案修正。

## 功能

- 每日 9:00 自动预约，脚本内部等待到点，规避 GitHub Actions 定时任务延迟
- 多账号支持，账号配置 JSON 化
- 门店智能选择：智能选店（有货优先、最近为主） / 最近门店 / 库存最多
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

## Web 控制台（界面化）

不想敲命令时，用本地网页控制台：

```powershell
cd D:\My_toolbox\imaotai\imaotai-actions
python -m webui
# 或双击 start_webui.bat
```

浏览器会自动打开 **http://127.0.0.1:8765**（只监听本机，不对外网开放）。

![Web 控制台](docs/screenshots/webui.png)

一键定位（自动填省/市/经纬度，WGS-84 已转 GCJ-02）：

![一键定位](docs/screenshots/webui-locate.png)

功能：

| 模块 | 说明 |
| --- | --- |
| 账号卡片 | 显示备注、脱敏手机号、地区、选店模式、Token 剩余天数 |
| 添加账号 | 网页内发短信验证码 → 输入验证码直接登录并保存；也支持粘贴 JSON 导入 |
| 一键定位 | 点「📍 自动获取当前位置」，浏览器定位后自动填充省/市/经纬度（WGS-84 已转 GCJ-02） |
| 一键运行 | 检查 / 查结果 / 领奖励 / 旅行 / 预约试跑 / 完整执行，日志实时滚动 |
| 设置 | 预约时间、默认商品、地区坐标、代理、奖励与旅行开关、5 种推送渠道 |
| 同步 GitHub | 一键把账号写入仓库 Secret `IMAOTAI_ACCOUNTS`，并同步省份/城市/坐标变量 |

控制台直接读写项目根目录的 `config.json` 与 `.env`，与命令行、计划任务、Actions 完全共用同一份配置。

### 定位方式（免费）

| 方式 | 精度 | 是否需要 Key |
| --- | --- | --- |
| 浏览器定位 | 取决于系统定位服务，桌面端可能只有城市级 | 否 |
| 地址解析（OpenStreetMap） | 小区/地标级，中文 POI 覆盖一般 | 否 |
| 地址解析（高德） | 门牌/POI 级，国内最准 | 需免费申请 Web 服务 Key |
| 高德拾取 | 手动点选，最准 | 否 |

**推荐**：设置里填入高德 Web 服务 Key（[免费申请](https://lbs.amap.com/dev/key/app)，选「Web服务」类型），地址解析和逆地理编码都会走高德；没有 Key 时可用「🗺 高德拾取」：在[高德坐标拾取器](https://lbs.amap.com/tools/picker)点选位置，复制「经度,纬度」粘贴到地址框，点「解析地址」即可。

浏览器返回的是 WGS-84 坐标，程序会自动转换为 i茅台/高德使用的 GCJ-02；高德拾取器与高德 API 返回的本身就是 GCJ-02，不会再重复转换。

安全约束：服务只绑定 `127.0.0.1`；所有写操作额外要求 `X-IMAOTAI-UI: 1` 请求头，防止其他网页跨站调用。

## 懒人包（免安装 Python）

不想装 Python、不想配环境，直接下载对应平台的压缩包：

**[→ 下载最新 Release](https://github.com/tianya066/imaotai-actions/releases/latest)**

| 平台 | 文件 | 启动方式 |
| --- | --- | --- |
| Windows x64 | `imaotai-lazy-windows-x64.zip` | 解压后双击 `imaotai-console.exe` 或 `start_console.bat` |
| Linux x64 | `imaotai-lazy-linux-x64.zip` | `chmod +x imaotai-console start.sh && ./start.sh` |
| macOS Apple Silicon | `imaotai-lazy-macos-arm64.zip` | 右键 `imaotai-console` → 打开（首次绕过 Gatekeeper） |
| macOS Intel | `imaotai-lazy-macos-x64.zip` | 同上 |

压缩包内已包含 Python 运行时、全部依赖和 Web 前端，解压即用：

```
imaotai-lazy-<平台>/
├── imaotai-console(.exe)   # 双击 = Web 控制台；带 --mode = 命令行
├── _internal/              # 内置 Python 与依赖
├── start_console.bat           # Windows 一键启动
├── start.sh                # Linux/macOS 一键启动
├── config.example.json     # 配置示例
└── README.txt
```

命令行/定时任务同样可用这个可执行文件：

```bash
./imaotai-console --mode all        # 完整执行
./imaotai-console --mode check      # 检查账号
./imaotai-console --mode query      # 查询结果
```

自己构建当前平台的包：

```bash
pip install -r requirements.txt pyinstaller
python packaging/build.py
# 产物：dist/imaotai-lazy-<平台>.zip
```

三平台自动构建由 `.github/workflows/build-release.yml` 完成：手动触发只产出 Artifact；推送 `v*` 标签（或填写 `release_tag`）会自动创建 GitHub Release 并附上全部压缩包。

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
| `shop_mode` | ❌ | `SMART` 智能选店 / `NEAREST` 最近门店 / `INVENTORY` 库存最多 |
| `product_ids` | ❌ | 商品 ID 数组；空则预约当日场次全部商品 |
| `mt_r` / `mt_sn` | ❌ | 查询结果接口的额外请求头 |
| `extra_headers` | ❌ | 自定义请求头对象 |

也兼容青龙脚本的 `KEN_IMAOTAI_ENV` 格式：

```
手机号$USER_ID$DEVICE_ID$MT_VERSION$['10941','10056']$AUTO^SMART^贵州省^贵阳市$26.598$106.707$TOKEN$COOKIE
```

多账号用 `&` 连接。

## 本地部署

两种本地部署方式，任选其一：

| 方式 | 适用场景 | 是否依赖 GitHub |
| --- | --- | --- |
| **A. Windows 计划任务** | 只想让电脑每天自动跑，不需要 GitHub | 否 |
| **B. 自托管 Actions Runner** | 保留 GitHub 的流水线、手动触发、日志与推送 | 是（本仓库当前使用此方式） |

### 方式 A：Windows 计划任务（纯本地）

**1）环境要求**

- Windows 10/11 或 Windows Server
- Python **3.12**（`python --version` 能输出版本号）
- 能直连 `app.moutai519.com.cn`（**不要挂梯子/代理**，境外出口会被 WAF 拦截）

**2）安装依赖**

```powershell
cd D:\My_toolbox\imaotai\imaotai-actions
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r requirements.txt
```

**3）登录并生成账号配置**

```powershell
python -m imaotai.login --mobile 你的手机号
# 收到短信后输入验证码，脚本会打印一段 JSON
```

如果本机发码返回 `HTTP 480 / code 4010`（发码被限流），先在 i茅台 App 内点一次“获取验证码”，再用：

```powershell
python -m imaotai.login --mobile 你的手机号 --skip-vcode --code 123456
```

**4）写入配置文件**

把上一步输出的 JSON 数组保存为项目根目录的 `config.json`（可直接复制 `config.example.json` 修改）：

```json
{
  "accounts": [
    {
      "label": "主账号",
      "mobile": "你的手机号",
      "user_id": "登录返回的 userId",
      "device_id": "登录时的 device_id",
      "token": "登录返回的 token",
      "cookie": "登录返回的 cookie",
      "mt_version": "1.9.20",
      "province": "四川省",
      "city": "成都市",
      "lat": "30.6667",
      "lng": "104.0667",
      "shop_id": "AUTO",
      "shop_mode": "SMART",
      "product_ids": []
    }
  ]
}
```

> `config.json` 已在 `.gitignore` 里，不会被提交。也可以改用项目根目录的 `.env`：
>
> ```ini
> IMAOTAI_ACCOUNTS={"accounts":[...]}
> IMAOTAI_PROVINCE=四川省
> IMAOTAI_CITY=成都市
> IMAOTAI_LAT=30.6667
> IMAOTAI_LNG=104.0667
> IMAOTAI_SHOP_MODE=SMART
> SCKEY=你的Server酱Key
> ```

**5）先验证再跑**

```powershell
python -m imaotai --mode check          # 验证 token 是否有效
python -m imaotai --mode query          # 查询申购记录
python -m imaotai --mode reserve --dry-run   # 走流程但不真正提交
python -m imaotai --mode all            # 完整执行
```

运行模式一览：

| `--mode` | 作用 | 建议时间 |
| --- | --- | --- |
| `all` | 预约 + 领奖 + 旅行 + 查结果 | 每日 08:55 启动 |
| `reserve` | 只做预约 | 09:00 |
| `rewards` | 只领耐力值/小茅运 | 任意 |
| `travel` | 只跑小茅运旅行（9:00-20:00） | 09:12 |
| `special` | 周末欢乐购 / 月末 / 生肖专场（可加 `--special weekend`） | 按活动时间 |
| `query` | 只查申购结果 | 18:10 |
| `check` | 只校验账号与 token | 任意 |

**6）注册 Windows 计划任务**

以**管理员** PowerShell 执行（路径按实际修改）：

```powershell
$py     = "D:\My_toolbox\imaotai\imaotai-actions\.venv\Scripts\python.exe"
$wd     = "D:\My_toolbox\imaotai\imaotai-actions"

$action  = New-ScheduledTaskAction -Execute $py -Argument "-m imaotai --mode all" -WorkingDirectory $wd
$trigger = New-ScheduledTaskTrigger -Daily -At 08:55
$setting = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 3)
Register-ScheduledTask -TaskName "iMaoTai-AutoReserve" -Action $action -Trigger $trigger -Settings $setting -RunLevel Highest

$action2  = New-ScheduledTaskAction -Execute $py -Argument "-m imaotai --mode query" -WorkingDirectory $wd
$trigger2 = New-ScheduledTaskTrigger -Daily -At 18:10
Register-ScheduledTask -TaskName "iMaoTai-QueryResult" -Action $action2 -Trigger $trigger2 -Settings $setting -RunLevel Highest
```

管理命令：

```powershell
Start-ScheduledTask  -TaskName "iMaoTai-AutoReserve"   # 立即跑一次
Get-ScheduledTaskInfo -TaskName "iMaoTai-AutoReserve"  # 看上次结果
Unregister-ScheduledTask -TaskName "iMaoTai-AutoReserve" -Confirm:$false
```

> 脚本内部会自己等到 09:00 再提交，所以计划任务设在 08:55 即可；即使延迟到 09:10，仍在 9:00-12:00 窗口内。

**7）代理（可选）**

如果本机必须走代理才能访问外网，设置环境变量（支持 `http://` 与 `socks5h://`）：

```powershell
$env:IMAOTAI_PROXY = "http://127.0.0.1:7897"
```

注意：**发码/登录建议直连**，代理出口在境外时容易被风控返回 `4010`。

### 方式 B：自托管 GitHub Actions Runner（本仓库当前方案）

GitHub 云 runner 的出口 IP 会被 `app.moutai519.com.cn` 直接返回 `HTTP 429`，所以本仓库使用本机 runner 执行。

**1）生成注册 token**（在仓库目录执行，token 1 小时有效）

```powershell
gh api -X POST repos/tianya066/imaotai-actions/actions/runners/registration-token --jq .token
```

**2）下载并解压 runner**

```powershell
$ProgressPreference = "SilentlyContinue"
New-Item -ItemType Directory -Force D:\actions-runner | Out-Null
Invoke-WebRequest "https://github.com/actions/runner/releases/download/v2.338.2/actions-runner-win-x64-2.338.2.zip" `
  -OutFile "$env:TEMP\actions-runner.zip"
Expand-Archive "$env:TEMP\actions-runner.zip" -DestinationPath D:\actions-runner -Force
```

**3）注册为 Windows 服务**

```powershell
cd D:\actions-runner
.\config.cmd --unattended `
  --url https://github.com/tianya066/imaotai-actions `
  --token <上一步的TOKEN> `
  --name imaotai-local `
  --labels self-hosted,Windows,X64,imaotai `
  --work D:\My_toolbox\imaotai\runner-work `
  --runasservice
```

**4）常用维护**

```powershell
Get-Service actions.runner.*            # 查看服务状态
Restart-Service actions.runner.tianya066-imaotai-actions.imaotai-local
gh api repos/tianya066/imaotai-actions/actions/runners --jq '.runners[] | {name,status,busy}'
```

**5）本机网络注意**

- runner 以 `NETWORK SERVICE` 身份运行，拉代码走系统级 git 配置。这台机器已执行：

  ```powershell
  git config --system http.proxy  http://127.0.0.1:7897
  git config --system https.proxy http://127.0.0.1:7897
  ```

  如果 Clash 端口变了，改这两项即可，否则 `actions/checkout` 会连接超时。
- 工作流不再使用 `actions/setup-python`（自托管 runner 上会联网下载 Python，慢且易失败），直接使用本机 `python`。
- 电脑 08:55 必须开机；关机则当天定时任务不会执行。

## 目录结构

```
imaotai-actions/
├── .github/workflows/imaotai.yml   # GitHub Actions
├── start_webui.bat                 # 双击启动 Web 控制台
├── webui/                          # 本地网页控制台（FastAPI + 原生前端）
│   ├── server.py                   # API：账号 / 设置 / 任务 / 日志流
│   ├── store.py                    # config.json 与 .env 读写
│   ├── jobs.py                     # 子进程任务与日志缓冲
│   └── static/                     # index.html / style.css / app.js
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
