# APK 分析记录（i茅台 1.9.20）

分析对象：`D:\My_toolbox\imaotai\imoutai.apk`

| 项目 | 值 |
| --- | --- |
| SHA-256 | `4c365758436ba7bc5ed2198ff8f559d0091bfe46416ae67cc9db74b479b35525` |
| 文件大小 | 64,823,725 bytes |
| 包名 | `com.moutai.mall` |
| versionName | **1.9.20** |
| versionCode | **10920** |
| minSdk / targetSdk | 24 / 33 |
| 启动 Activity | `com.moutai.mall.module.splash.SplashActivity` |

## 与 App Store 一致性

- iTunes Lookup API（`id=1600482450`）返回 `version = 1.9.20`
- `currentVersionReleaseDate = 2026-11-28T16:01:21Z`
- `bundleId = com.moutai.mall`

结论：本地 APK 即当前最新版本。

## 壳与加固

APK 为加固包，业务代码不在明文中：

- `lib/arm64-v8a/libDexHelper.so`、`libdexvmp.so`、`libenc.so`
- `libbangcle_risk.so`、`libhaotiansec.so`、`libmtsdk.so`
- `classes.dex` 约 23 MB，为壳 Dex
- 全包字节搜索未命中 `2af72f100c356273d46284f6fd1dfc08`、`qbhajinldepmucsonaaaccgypwuvcjaa`、`app.moutai519.com.cn`、`/xhr/front/mall/reservation/add` 等明文常量

因此接口常量、签名算法沿用 1.9.x 系列脚本验证过的值，并通过线上接口行为复核。

## 线上接口复核（2026-12-02）

`GET https://static.moutai519.com.cn/mt-backend/xhr/front/mall/index/session/get/{当天0点毫秒}`：

- 返回 `code = 2000`
- `data.sessionStatus` 存在
- `data.sessionId = 0`（当前 17:36，非预约时段）
- `data.indexShowInfo.reservationPolicy.content` 明确：
  - **预约申购时间：每日 9:00-12:00**
  - **申购成功当日 18 时之前选择支付方式**
  - **每日 18:00 后公布申购结果**

这修正了旧脚本「9:00-10:00」和「次日 18:00 前支付」的错误。

## 离线资源配置

`assets/rescache/config.json` 声明了 9 类缓存资源（`mtshops`、`myserviceshops_zip`、`mttracking`、`addressConfig`、`mtappconfig` 等），内嵌 zip 中的门店 JSON 结构为：

```json
{
  "shopId": "100130200005",
  "name": "门店名称",
  "provinceName": "河北省",
  "cityName": "唐山市",
  "lat": 39.650652,
  "lng": 118.166549,
  "openStartTime": "9:00",
  "openEndTime": "18:00"
}
```

字段与 `client.get_city_shops()` 的解析逻辑一致，证明门店资源结构未变。

## 对脚本的影响

1. `MT-APP-Version` 默认使用 `1.9.20`
2. 预约窗口改为 9:00-12:00
3. 支付提示改为「当日 18:00 前」
4. 门店字段按 `provinceName` / `cityName` / `lat` / `lng` / `shopId` 解析
5. `assets/RiskStub.dex`、`libmtsdk.so` 等风控组件表明请求头需保持完整（`MT-Device-ID`、`MT-Info`、`MT-K`、`MT-Token` 等）

