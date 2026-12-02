"""接口常量与内置配置。"""

from __future__ import annotations

BASE_APP = "https://app.moutai519.com.cn"
BASE_STATIC = "https://static.moutai519.com.cn"
BASE_H5 = "https://h5.moutai519.com.cn"

APP_BUNDLE_ID = "com.moutai.mall"
UA_IOS = "iOS;16.3;Apple;?unrecognized?"
MT_INFO = "028e7f96f6369cafe1d105579c5b9377"

# 请求签名与 actParam 加密常量（1.9.x 系列沿用）
SALT = "2af72f100c356273d46284f6fd1dfc08"
AES_KEY = "qbhajinldepmucsonaaaccgypwuvcjaa"
AES_IV = "2018534749963515"

# 与本地 APK versionName 1.9.20 / versionCode 10920 对齐；可被环境变量覆盖
DEFAULT_MT_VERSION = "1.9.20"
DEFAULT_MT_VERSION_CODE = 10920

ITUNES_LOOKUP_URL = "https://itunes.apple.com/cn/lookup?id=1600482450"

# 预约申购窗口（来自 App 内 reservationPolicy 文案：每日 9:00-12:00）
RESERVE_START_HOUR = 9
RESERVE_END_HOUR = 12

SHOP_MODE_SMART = "SMART"
SHOP_MODE_NEAREST = "NEAREST"
SHOP_MODE_INVENTORY = "INVENTORY"
SHOP_MODES = {SHOP_MODE_SMART, SHOP_MODE_NEAREST, SHOP_MODE_INVENTORY}

# 商品 ID → 名称，仅用于日志展示；未收录的 ID 原样显示
ITEM_NAMES = {
    "10941": "贵州茅台酒（乙巳蛇年）53%vol 500ml",
    "10056": "贵州茅台酒（甲辰龙年）53%vol 500ml",
    "10057": "贵州茅台酒（甲辰龙年）53%vol 375ml×2",
    "10058": "贵州茅台酒（甲辰龙年）53%vol 500ml×2",
    "10339": "茅台1935",
    "10213": "贵州茅台酒（散花飞天）53%vol 500ml",
    "10031": "贵州茅台酒（珍品）53%vol 500ml",
    "10032": "贵州茅台酒（精品）53%vol 500ml",
    "10033": "贵州茅台酒（15）53%vol 500ml",
    "10034": "贵州茅台酒（30）53%vol 500ml",
    "10035": "贵州茅台酒（50）53%vol 500ml",
    "10036": "贵州茅台酒（彩釉珍品）53%vol 500ml",
}

# 特殊场次接口类型
SPECIAL_SESSION_TYPES = {
    "weekend": "周末欢乐购",
    "zodiac": "生肖专场",
    "month_end": "月末专场",
}

