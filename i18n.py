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
        "act_news": "Загружаю свежую новость…",
        "act_chart": "Обновляю график {ticker}…",
        "act_board": "Обновляю сводку 2×2…",
        "act_pet": "Обновляю питомца ({ticker})…",
        "act_alert": "Сообщение поставлено в очередь",
        "act_unknown": "Неизвестная команда",
        "next_news": "Следующая новость через {m} мин {s:02d} с",
        "next_news_off": "Автопоказ новостей выключен в этом режиме",
        "lbl_news": "Новость",
        "lbl_chart": "График",
        "lbl_alert": "Сообщение",
        "lbl_waiting": "Ожидание…",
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
        "act_news": "Fetching latest news…",
        "act_chart": "Updating {ticker} chart…",
        "act_board": "Updating 2×2 board…",
        "act_pet": "Updating pet ({ticker})…",
        "act_alert": "Alert queued",
        "act_unknown": "Unknown command",
        "next_news": "Next news in {m}m {s:02d}s",
        "next_news_off": "Auto news is off in this mode",
        "lbl_news": "News",
        "lbl_chart": "Chart",
        "lbl_alert": "Alert",
        "lbl_waiting": "Waiting…",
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
        "act_news": "正在获取最新财经新闻…",
        "act_chart": "正在更新 {ticker} 行情…",
        "act_board": "正在更新 2×2 市场看板…",
        "act_pet": "正在更新电子宠物 ({ticker})…",
        "act_alert": "自定义通知已加入队列",
        "act_unknown": "未知指令",
        "next_news": "下一条新闻倒计时 {m}分{s:02d}秒",
        "next_news_off": "当前模式已关闭自动新闻",
        "lbl_news": "新闻",
        "lbl_chart": "行情",
        "lbl_alert": "通知",
        "lbl_waiting": "等待中…",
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
