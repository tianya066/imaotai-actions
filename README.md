# i茅台自动预约工具

> Web 控制台 · 免安装懒人包 · GitHub Actions

[![Release](https://img.shields.io/github/v/release/tianya066/imaotai-actions?label=release)](https://github.com/tianya066/imaotai-actions/releases/latest)
[![Python](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)](#下载)

基于最新版 i茅台 App **1.9.20（versionCode 10920）** 的自动预约工具，支持多账号、智能选店、奖励领取、小茅运旅行和申购结果查询。

APK 核对记录见 [docs/apk-analysis.md](docs/apk-analysis.md)：本地包 `com.moutai.mall` 为 1.9.20，与 App Store 当前版本一致；预约窗口与支付时限已按 App 内 `reservationPolicy` 文案修正。

---

## 三种用法，按需选择

| 方式 | 适合谁 | 需要什么 |
| --- | --- | --- |
| **[懒人包](#下载)** | 不想装 Python、双击就用 | Windows / Linux / macOS |
| **[源码 + Web 控制台](#方式二源码--web-控制台)** | 想自己改代码、用本机定时任务 | Python 3.12 |
| **[GitHub Actions](#方式三github-actions)** | 想云端托管、多设备管理 | GitHub 仓库 + 自托管 runner |

---

## 下载

**[→ 最新 Release](https://github.com/tianya066/imaotai-actions/releases/latest)**

| 平台 | 文件 | 启动 |
| --- | --- | --- |
| Windows x64 | `imaotai-lazy-windows-x64.zip` | 双击 `imaotai-console.exe` 或 `start_console.bat` |
| Linux x64 | `imaotai-lazy-linux-x64.zip` | `chmod +x imaotai-console start.sh && ./start.sh` |
| macOS Apple Silicon | `imaotai-lazy-macos-arm64.zip` | 右键 `imaotai-console` → 打开 |
| macOS Intel | `imaotai-lazy-macos-x64.zip` | 同上 |

压缩包内置 Python 运行时、依赖和前端，解压即用。首次打开如果被系统安全提示拦截，选择「仍要运行」；macOS 也可执行：

```bash
xattr -dr com.apple.quarantine imaotai-console
```

---

## 界面预览

![Web 控制台](docs/screenshots/webui.png)

一键定位（地址解析 / 高德拾取 / 浏览器定位）：

![定位](docs/screenshots/webui-locate.png)

---

## 功能

**预约**
- 每日 9:00 自动预约，脚本内部等待到点，规避定时任务延迟
- 多账号、多商品；商品留空则预约当日场次全部商品
- 智能选店：有货优先最近 / 最近门店 / 库存最多
- 门店不可预约时自动换店重试
- 按业务码判断结果（`2000` 成功、`4820` 版本受限），不只看 HTTP 200

**账号与奖励**
- 短信验证码登录，网页内直接添加账号
- 自动领取耐力值、累计申购 7/14/21/28 天小茅运、7 日连续申购奖励
- 小茅运旅行（9:00–20:00，耐力 ≥100 自动出发）
- 周末欢乐购 / 月末专场 / 生肖专场

**运行与通知**
- 申购结果查询（每日 18:00 后）
- Server酱 / PushPlus / Telegram / Bark / 通用 Webhook
- App 版本自动探测（iTunes Lookup API），失败回退缓存

---

## 快速开始

### 方式一：懒人包

1. 下载对应平台压缩包并解压
2. 运行 `imaotai-console`（Windows 双击 exe）
3. 浏览器打开 **http://127.0.0.1:8765**
4. 「添加账号」→ 手机号 + 验证码登录
5. 「📍 浏览器定位」或「解析地址」填好地区
6. 点「检查」验证，再点「完整执行」

命令行/定时任务也用同一个可执行文件：

```bash
./imaotai-console --mode check
./imaotai-console --mode all
./imaotai-console --mode query
```

### 方式二：源码 + Web 控制台

```powershell
git clone https://github.com/tianya066/imaotai-actions.git
cd imaotai-actions
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

python -m imaotai.login --mobile 你的手机号   # 按提示输入验证码
python -m webui                              # 启动网页控制台
```

Linux/macOS 把激活命令换成 `source .venv/bin/activate`，启动用 `python -m webui`。

> 本机发码返回 `HTTP 480 / code 4010` 时，先在 i茅台 App 内点一次「获取验证码」，再用：
> `python -m imaotai.login --mobile 你的手机号 --skip-vcode --code 123456`

### 方式三：GitHub Actions

1. Fork 本仓库到自己的账号
2. **Settings → Secrets and variables → Actions → New repository secret** 添加：
   - `IMAOTAI_ACCOUNTS`：账号 JSON 数组（见[配置](#配置)）
3. 可选 Variables：`IMAOTAI_RESERVE_TIME`、`IMAOTAI_PRODUCT_IDS`、`IMAOTAI_PROVINCE`、`IMAOTAI_CITY`、`IMAOTAI_LAT`、`IMAOTAI_LNG`、`IMAOTAI_SHOP_MODE`
4. 启用 Actions

> **必须使用自托管 runner**：i茅台 `app.moutai519.com.cn` / `h5.moutai519.com.cn` 会对 GitHub 云机房出口 IP 返回 `HTTP 429`。工作流默认 `runs-on: [self-hosted, Windows, X64, imaotai]`。

<details>
<summary>自托管 Runner 安装（Windows，点开）</summary>

```powershell
# 1) 生成注册 token（1 小时有效）
gh api -X POST repos/tianya066/imaotai-actions/actions/runners/registration-token --jq .token

# 2) 下载并解压 runner
$ProgressPreference = "SilentlyContinue"
New-Item -ItemType Directory -Force D:\actions-runner | Out-Null
Invoke-WebRequest "https://github.com/actions/runner/releases/download/v2.338.2/actions-runner-win-x64-2.338.2.zip" `
  -OutFile "$env:TEMP\actions-runner.zip"
Expand-Archive "$env:TEMP\actions-runner.zip" -DestinationPath D:\actions-runner -Force

# 3) 注册为 Windows 服务
cd D:\actions-runner
.\config.cmd --unattended `
  --url https://github.com/tianya066/imaotai-actions `
  --token <上一步的TOKEN> `
  --name imaotai-local `
  --labels self-hosted,Windows,X64,imaotai `
  --work D:\My_toolbox\imaotai\runner-work `
  --runasservice

# 4) 查看状态
Get-Service actions.runner.*
gh api repos/tianya066/imaotai-actions/actions/runners --jq '.runners[] | {name,status}'
```

如本机直连 GitHub 不稳定，给系统级 git 配代理：

```powershell
git config --system http.proxy  http://127.0.0.1:7897
git config --system https.proxy http://127.0.0.1:7897
```

</details>

---

## Web 控制台

启动：`python -m webui`（或双击 `start_webui.bat`），地址 `http://127.0.0.1:8765`。

| 模块 | 说明 |
| --- | --- |
| 账号卡片 | 备注、脱敏手机号、地区、选店模式、登录剩余天数 |
| 添加账号 | 网页内发码登录；也支持粘贴 JSON 导入（自动展开 `{"accounts":[...]}`） |
| 编辑账号 | 独立编辑表单，只改备注/地区/选店/商品，凭证留空即保留；不会重置已有门店与商品范围 |
| 一键运行 | 检查 / 查结果 / 领奖励 / 旅行 / 预约试跑 / 完整执行，日志实时输出 |
| 设置 | 预约时间、默认商品、地区坐标、代理、奖励/旅行开关、5 种推送；编辑时轮询不覆盖未保存内容 |
| 同步 GitHub | 需勾选确认目标仓库；本地无含 token 账号时拒绝覆盖远端 Secret |
| **内置定时** | 控制台常驻时到点自动执行 `all` / `query`，默认关闭，需在设置里开启 |
| **开机自启** | 一键注册 Windows 登录自启，保证定时生效 |

服务只监听 `127.0.0.1`，并校验 Host 头（防 DNS rebinding）；所有接口要求 `X-IMAOTAI-UI: 1` 请求头（日志流因浏览器限制只校验本机来源）。列表接口只返回脱敏手机号与稳定内部 id，完整资料走按需读取的详情接口；代理密码在返回中脱敏。

### 内置定时

控制台启动后带一个调度线程（默认**关闭**，需在设置里开启），到点自动触发：

| 时间 | 动作 |
| --- | --- |
| 默认 08:55 | `--mode all`（等 09:00 提交预约 + 领奖励 + 旅行） |
| 默认 18:10 | `--mode query`（查当日结果） |

调度以北京时间为准，与业务窗口一致。**先派发、后记账**：任务因占用未启动时不会记为“已运行”，会在 10 分钟宽限窗口内自动补跑；每次派发的 job_id 与终态（成功/失败/被占用）都记录在 `.cache/scheduler_state.json`，界面可见。

> 内置定时与 GitHub Actions 是两套独立调度。若同时启用，可能对同一账号重复触发。请二选一：用内置定时时，关闭 Actions 的 schedule，或反之。

**前提是控制台必须常驻**，因此提供「开机自启控制台（Windows）」开关：勾选后注册计划任务 `iMaoTai-Console`（登录时启动），关闭 Windows 会终止控制台和定时。

Linux / macOS 用 cron 或 systemd 保持常驻即可：

```bash
# crontab -e
@reboot cd /path/to/imaotai-actions && nohup .venv/bin/python -m webui --no-browser >/dev/null 2>&1 &
```

### 定位方式（免费）

| 方式 | 精度 | 需要 Key |
| --- | --- | --- |
| 浏览器定位 | 取决于系统定位服务，桌面端可能只有城市级 | 否 |
| 地址解析（OpenStreetMap） | 小区/地标级，中文 POI 覆盖一般 | 否 |
| 地址解析（高德） | 门牌/POI 级，国内最准 | 需免费申请 Web 服务 Key |
| 高德拾取 | 手动点选，最准 | 否 |

**推荐一：高德 Web 服务 Key**

1. 打开 <https://lbs.amap.com/dev/key/app>，注册并实名认证
2. 创建应用 → 添加 Key → 服务平台选「Web服务」
3. 粘贴到「设置 → 高德 Web 服务 Key」保存

**推荐二：高德拾取（无需 Key）**

1. 点「🗺 高德拾取」打开 <https://lbs.amap.com/tools/picker>
2. 地图上点选门店位置，复制「经度,纬度」，如 `104.069210,30.664284`
3. 粘贴到地址框，点「解析地址」

浏览器定位返回 WGS-84，程序自动转 GCJ-02；高德拾取器/高德 API 本身是 GCJ-02，不会重复转换。浏览器定位会显示精度，超过 1000 米会提示改用地址解析。

---

## 命令行

```bash
python -m imaotai --mode check          # 检查账号
python -m imaotai --mode query          # 查询申购结果
python -m imaotai --mode rewards        # 领取耐力值/小茅运
python -m imaotai --mode travel         # 小茅运旅行
python -m imaotai --mode reserve --dry-run   # 预约试跑
python -m imaotai --mode all            # 完整执行
python -m imaotai --mode special --special weekend  # 周末欢乐购
```

| 模式 | 作用 | 建议时间 |
| --- | --- | --- |
| `all` | 预约 + 奖励 + 旅行 + 查结果 | 08:55 启动 |
| `reserve` | 只预约 | 09:00 |
| `rewards` | 只领耐力值/小茅运 | 任意 |
| `travel` | 只跑旅行（9:00–20:00） | 09:12 |
| `special` | 周末/月末/生肖专场 | 按活动 |
| `query` | 只查结果 | 18:10 |
| `check` | 只校验账号 | 任意 |

**退出码**：任一账号出现错误即返回非零（`0` 全部正常，`1` 有账号级失败，`2` 无可用账号）。计划任务与 Actions 可据此判断是否成功，不再出现“检查失败但退出码 0”。

**`--dry-run` 语义**：只读预演。跳过预约提交、奖励领取、旅行、以及推送通知，不产生任何写操作。用于安全验证配置与选店逻辑。

---

## 配置

### 账号 JSON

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

### 账号字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `mobile` | ✅ | 手机号 |
| `user_id` | ✅ | 登录返回的 userId |
| `device_id` | ✅ | 设备 ID，登录时生成，保持稳定 |
| `token` | ✅ | 登录返回的 token |
| `cookie` | ❌ | 登录 cookie；缺省用 token 构造游戏侧 Cookie |
| `mt_version` | ❌ | 账号级版本号覆盖 |
| `province` / `city` | `shop_id=AUTO` 时必填 | 省份/城市全称 |
| `lat` / `lng` | `shop_id=AUTO` 且 `SMART`/`NEAREST` 时必填 | 纬度/经度（GCJ-02） |
| `shop_id` | ❌ | 固定门店 ID；`AUTO` 自动选店 |
| `shop_mode` | ❌ | `SMART` 智能选店 / `NEAREST` 最近门店 / `INVENTORY` 库存最多 |
| `product_ids` | ❌ | 商品 ID 数组；空则预约当日全部商品 |
| `mt_r` / `mt_sn` | ❌ | 查询结果接口的额外请求头 |
| `extra_headers` | ❌ | 自定义请求头对象 |

### 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `IMAOTAI_ACCOUNTS` | — | 账号 JSON 字符串 |
| `IMAOTAI_ACCOUNTS_FILE` | `./config.json` | 账号 JSON 文件路径 |
| `IMAOTAI_RESERVE_TIME` | `09:00` | 预约开始时间（北京时间） |
| `IMAOTAI_PRODUCT_IDS` | 空 | 默认商品 ID，逗号分隔 |
| `IMAOTAI_PROVINCE` / `IMAOTAI_CITY` | 空 | 默认省份/城市 |
| `IMAOTAI_LAT` / `IMAOTAI_LNG` | 空 | 默认经纬度 |
| `IMAOTAI_SHOP_MODE` | `SMART` | 默认选店模式 |
| `IMAOTAI_ENABLE_REWARDS` | `true` | 是否领奖励 |
| `IMAOTAI_ENABLE_TRAVEL` | `true` | 是否跑旅行 |
| `IMAOTAI_PROXY` | 空 | HTTP/SOCKS 代理，如 `http://127.0.0.1:7897` |
| `IMAOTAI_AMAP_KEY` | 空 | 高德 Web 服务 Key（地址解析更准） |

也兼容青龙的 `KEN_IMAOTAI_ENV` 格式：

```
手机号$USER_ID$DEVICE_ID$MT_VERSION$['10941','10056']$AUTO^SMART^四川省^成都市$30.6667$104.0667$TOKEN$COOKIE
```

多账号用 `&` 连接。

---

## 定时运行

### Windows 计划任务

```powershell
$py = "D:\My_toolbox\imaotai\imaotai-actions\.venv\Scripts\python.exe"
$wd = "D:\My_toolbox\imaotai\imaotai-actions"
$action  = New-ScheduledTaskAction -Execute $py -Argument "-m imaotai --mode all" -WorkingDirectory $wd
$trigger = New-ScheduledTaskTrigger -Daily -At 08:55
$setting = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 3)
Register-ScheduledTask -TaskName "iMaoTai-AutoReserve" -Action $action -Trigger $trigger -Settings $setting -RunLevel Highest
```

### Linux / macOS cron

```cron
55 8 * * * cd /path/to/imaotai-actions && .venv/bin/python -m imaotai --mode all >> .cache/cron.log 2>&1
10 18 * * * cd /path/to/imaotai-actions && .venv/bin/python -m imaotai --mode query >> .cache/cron.log 2>&1
```

### GitHub Actions

- `55 0 * * *` UTC（北京 08:55）→ 预约
- `10 10 * * *` UTC（北京 18:10）→ 查询

> 若本机已开启控制台内置定时，请在仓库里禁用该 workflow 的 schedule（或反之），避免两套调度对同一账号重复触发。

---

## 常见问题

**Q：GitHub 云 runner 返回 429？**
i茅台对云机房 IP 段直接拦截，必须使用自托管 runner，或在 Secrets 配置 `IMAOTAI_PROXY` 指向大陆出口代理。

**Q：懒人包到点没自动预约？**
先确认三件事：① 控制台在运行（内置定时默认关闭，需在「设置 → 定时任务」开启）；② 电脑在触发时刻未睡眠/关机（可勾选开机自启）；③ 该模式此前未成功（界面会显示上次结果）。定时任务被占用时在 10 分钟宽限内补跑，超时则记为未运行，界面可见原因。

**Q：懒人包的产物怎么校验完整性？**
每个 Release 附带 `*.zip.sha256`，下载后执行 `Get-FileHash`（Windows）或 `sha256sum`（Linux/macOS）比对。

**Q：发码返回 `HTTP 480 / 4010`？**
发码被限流或代理出口被风控。等 60 秒再试，**不要走境外代理**；也可先在 App 内发码，再用 `--skip-vcode` 登录。

**Q：`sessionId=0` / 商品列表为空？**
不在预约时段或场次未开放。每天 9:00 前后才会返回 `itemList`，脚本会在窗口内轮询。

**Q：Token 多久过期？**
JWT 一般 30 天左右。启动时会解析 `exp`，过期账号会提示重新登录；重新执行 `python -m imaotai.login` 后更新 Secret/配置。

**Q：浏览器定位偏差大？**
桌面浏览器常回退到 IP/WiFi 定位，精度可能几公里。改用「解析地址」或「高德拾取」。

**Q：会重复预约吗？**
同一账号同一商品当天重复提交会被服务端拒绝；Actions 使用 `concurrency` 串行，本地任务单实例运行。

**Q：macOS 打不开？**
未签名应用，右键 → 打开，或执行 `xattr -dr com.apple.quarantine imaotai-console`。

---

## 项目结构

```
imaotai-actions/
├── imaotai/                 # 核心库（API / 加密 / 配置 / 业务）
├── webui/                   # 本地 Web 控制台（FastAPI + 原生前端）
├── packaging/               # PyInstaller 懒人包构建
├── tests/                   # 单元与接口测试
├── docs/                    # APK 分析、截图
├── .github/workflows/       # Actions：自动预约、三平台打包
├── start_webui.bat          # Windows 一键启动控制台
├── config.example.json
└── requirements.txt
```

开发自检：

```bash
pytest -q
ruff check imaotai webui tests packaging
python packaging/build.py     # 构建当前平台懒人包
python packaging/smoke_test.py  # 校验产物：CLI 与网页任务都到达业务入口
```

懒人包发布前，CI 会依次跑「测试门槛 → 构建 → 冒烟测试 → 上传（含 sha256）」，冒烟不通过则不产出可发布产物。

---

## 参考与说明

- [AkenClub/ken-iMoutai-Script](https://github.com/AkenClub/ken-iMoutai-Script)（青龙多脚本方案）
- [397179459/iMaoTai-reserve](https://github.com/397179459/iMaoTai-reserve)（GitHub Actions 方案）

本项目仅用于学习与接口研究，请自行评估使用风险；账号、Token 等敏感信息只保存在本地 `config.json` / `.env` / GitHub Secrets，不会提交到仓库。
