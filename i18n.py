"""Локализация интерфейса и экранов SmallTV-Ultra (RU / EN / ZH)."""

from __future__ import annotations

VALID_UI_LANGS = ("ru", "en", "zh")

SCREEN_STRINGS: dict[str, dict[str, str]] = {
    "ru": {
        "updated": "Обн.",
        "alert_tag": "СООБЩЕНИЕ",
        "bull": "БЫК",
        "bear": "МЕДВЕДЬ",
        "speed": "СКОРОСТЬ",
        "per_hour": "%/ч",
        "stat_hunger": "СЫТ",
        "stat_happy": "РАД",
        "stat_energy": "ЭНР",
        "tf_today": "СЕГОДНЯ",
        "tf_last": "ПОСЛ.",
        "tf_5d": "5 ДНЕЙ",
        "tf_1m": "1 МЕС",
        "tf_12h": "12Ч",
        "mood_bullish": "БЫЧЬЕ НАСТРОЕНИЕ",
        "mood_bearish": "МЕДВЕЖЬЯ ГРУСТЬ",
        "mood_neutral": "СПОКОЙНЫЙ ТРЕЙД",
        "mood_hungry": "ХОЧЕТСЯ ПЕРЕКУСИТЬ",
        "mood_sleep": "СПИТ ПОСЛЕ ТОРГОВ",
        "mood_feed": "ВКУСНЫЙ КОФЕ И РОЛЛ",
        "mood_play": "ИГРАЕТ СО СВЕЧАМИ",
        "mood_pet": "МУРЧИТ ОТ РАДОСТИ",
    },
    "en": {
        "updated": "Upd.",
        "alert_tag": "ALERT",
        "bull": "BULL",
        "bear": "BEAR",
        "speed": "SPEED",
        "per_hour": "%/h",
        "stat_hunger": "HUN",
        "stat_happy": "HAP",
        "stat_energy": "ENR",
        "tf_today": "TODAY",
        "tf_last": "LAST",
        "tf_5d": "5D",
        "tf_1m": "1M",
        "tf_12h": "12H",
        "mood_bullish": "BULLISH VIBES",
        "mood_bearish": "BEARISH BLUES",
        "mood_neutral": "CALM TRADING",
        "mood_hungry": "FEELING HUNGRY",
        "mood_sleep": "SLEEPING AFTER BELL",
        "mood_feed": "COFFEE & SNACK",
        "mood_play": "PLAYING CANDLES",
        "mood_pet": "HAPPY PURRING",
    },
    "zh": {
        "updated": "更新",
        "alert_tag": "通知",
        "bull": "牛市",
        "bear": "熊市",
        "speed": "速度",
        "per_hour": "%/时",
        "stat_hunger": "饱食",
        "stat_happy": "心情",
        "stat_energy": "精力",
        "tf_today": "今日",
        "tf_last": "近期",
        "tf_5d": "5日",
        "tf_1m": "1月",
        "tf_12h": "12时",
        "mood_bullish": "牛气冲天",
        "mood_bearish": "熊市emo中",
        "mood_neutral": "稳健盯盘",
        "mood_hungry": "肚子饿了",
        "mood_sleep": "收盘休息中",
        "mood_feed": "美味咖啡点心",
        "mood_play": "开心玩K线",
        "mood_pet": "开心撒娇中",
    },
}

_TF_KEY_MAP = {
    "СЕГОДНЯ": "tf_today",
    "ПОСЛ.": "tf_last",
    "5 ДНЕЙ": "tf_5d",
    "1 МЕС": "tf_1m",
    "12Ч": "tf_12h",
}


def norm_lang(lang: str | None) -> str:
    return lang if lang in SCREEN_STRINGS else "ru"


def tr(lang: str | None, key: str) -> str:
    lg = norm_lang(lang)
    return SCREEN_STRINGS[lg].get(key, SCREEN_STRINGS["ru"].get(key, key))


def tr_timeframe(label: str, lang: str | None) -> str:
    key = _TF_KEY_MAP.get(label)
    return tr(lang, key) if key else label


def tr_mood(mood: str, lang: str | None) -> str:
    return tr(lang, f"mood_{mood}")
