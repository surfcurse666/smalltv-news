"""Настройки по умолчанию для SmallTV-Ultra: Новости (RU/ZH/EN), Биржи мира и Тамагочи."""

# Адрес устройства SmallTV-Ultra в локальной сети
DEVICE_URL = "http://192.168.0.126"

# Имена файлов на устройстве (перезаписываются по одному имени)
DEVICE_NEWS_FILENAME = "news.gif"
DEVICE_WEATHER_FILENAME = "weather.gif"
DEVICE_CHART_FILENAME = "moex.jpg"
DEVICE_BOARD_FILENAME = "board.jpg"
DEVICE_PET_FILENAME = "pet.gif"
DEVICE_ALERT_FILENAME = "alert.jpg"

# Тип прошивки: "open" (GeekMagic-Open-Firmware, RGB565 без износа флеша) или "stock" (Ultra-V9.0.54)
DEFAULT_FIRMWARE_TYPE = "open"
DEFAULT_API_TOKEN = "your_secure_token_here"
DEFAULT_WEATHER_CITY = "Новосибирск"

# Номер темы/режима "Photo Album" на стоковой прошивке Ultra-V9.0.54
SEND_THEME_BEFORE_IMG = True
PHOTO_THEME_ID = 3

# Веб-пульт управления на ПК
WEB_HOST = "127.0.0.1"
WEB_PORT = 8000

# Расписание по умолчанию (можно менять прямо в веб-пульте)
DEFAULT_MODE = "news_moex"      # "news_moex" | "board" | "pet" | "pause"
NEWS_INTERVAL_SEC = 15 * 60     # Показывать новую новость каждые 15 минут
NEWS_DISPLAY_SEC = 25           # Сколько секунд держать новость до перехода к графику
CHART_REFRESH_SEC = 5 * 60      # Как часто проверять обновление графика / сводки / тамагочи

# Ночной режим и яркость экрана (0..100)
NIGHT_MODE_ENABLED = True
NIGHT_START_HOUR = 0
NIGHT_END_HOUR = 8
DAY_BRIGHTNESS = 80
NIGHT_BRIGHTNESS = 18

# Ограничение размера GIF (на Ultra-V9.0.54 свободно ~417 КБ вместе со стоковыми файлами)
MAX_GIF_BYTES = 200_000
GIF_FADE_FRAMES = 5
GIF_BG_HOLD_MS = 900
GIF_FRAME_MS = 120
GIF_END_HOLD_MS = 20_000

# Тикер по умолчанию
MOEX_TICKER = "IMOEX"
MOEX_DISPLAY_TITLE = "IMOEX"
MOEX_ASSET_TYPE = "index"       # "index" | "share" | "currency" | "crypto"
MOEX_SOURCE = "moex"            # "moex" | "yahoo" | "binance"
MOEX_EXCHANGE = "MOEX"

# Быстрый выбор тикеров разных бирж в веб-пульте
TICKER_PRESETS = [
    # Россия (MOEX)
    {"ticker": "IMOEX", "title": "IMOEX", "type": "index", "source": "moex", "exchange": "MOEX", "label": "RU • Индекс МосБиржи"},
    {"ticker": "RTSI", "title": "RTSI", "type": "index", "source": "moex", "exchange": "MOEX", "label": "RU • Индекс РТС"},
    {"ticker": "RGBITR", "title": "RGBITR", "type": "index", "source": "moex", "exchange": "MOEX", "label": "RU • ОФЗ (RGBITR)"},
    {"ticker": "SBER", "title": "SBER", "type": "share", "source": "moex", "exchange": "MOEX", "label": "RU • Сбербанк"},
    {"ticker": "GAZP", "title": "GAZP", "type": "share", "source": "moex", "exchange": "MOEX", "label": "RU • Газпром"},
    {"ticker": "LKOH", "title": "LKOH", "type": "share", "source": "moex", "exchange": "MOEX", "label": "RU • ЛУКОЙЛ"},
    {"ticker": "YDEX", "title": "YDEX", "type": "share", "source": "moex", "exchange": "MOEX", "label": "RU • Яндекс"},
    {"ticker": "CNYRUB_TOM", "title": "CNY/RUB", "type": "currency", "source": "moex", "exchange": "MOEX", "label": "RU • Юань / Рубль"},
    # Китай и Гонконг (SSE / SZSE / HKEX)
    {"ticker": "000001.SS", "title": "上证指数", "type": "index", "source": "yahoo", "exchange": "SSE", "label": "CN • Shanghai Composite"},
    {"ticker": "399001.SZ", "title": "深证成指", "type": "index", "source": "yahoo", "exchange": "SZSE", "label": "CN • Shenzhen Component"},
    {"ticker": "^HSI", "title": "HSI", "type": "index", "source": "yahoo", "exchange": "HKEX", "label": "HK • Hang Seng Index"},
    {"ticker": "9988.HK", "title": "BABA.HK", "type": "share", "source": "yahoo", "exchange": "HKEX", "label": "HK • Alibaba Group"},
    # США (NYSE / NASDAQ)
    {"ticker": "^GSPC", "title": "S&P 500", "type": "index", "source": "yahoo", "exchange": "NYSE", "label": "US • S&P 500"},
    {"ticker": "^IXIC", "title": "NASDAQ", "type": "index", "source": "yahoo", "exchange": "NASDAQ", "label": "US • NASDAQ Composite"},
    {"ticker": "NVDA", "title": "NVDA", "type": "share", "source": "yahoo", "exchange": "NASDAQ", "label": "US • NVIDIA"},
    {"ticker": "AAPL", "title": "AAPL", "type": "share", "source": "yahoo", "exchange": "NASDAQ", "label": "US • Apple"},
    # Крипто и сырьё (Binance / COMEX)
    {"ticker": "BTCUSDT", "title": "BTC/USD", "type": "crypto", "source": "binance", "exchange": "BINANCE", "label": "CRYPTO • Bitcoin"},
    {"ticker": "ETHUSDT", "title": "ETH/USD", "type": "crypto", "source": "binance", "exchange": "BINANCE", "label": "CRYPTO • Ethereum"},
    {"ticker": "BZ=F", "title": "BRENT", "type": "index", "source": "yahoo", "exchange": "ICE", "label": "OIL • Нефть Brent"},
    {"ticker": "GC=F", "title": "GOLD", "type": "index", "source": "yahoo", "exchange": "COMEX", "label": "METAL • Золото"},
]

# Наборы для карточки «Сводка 2×2» по биржам
BOARD_PRESETS = {
    "moex": {
        "title": "MOEX СВОДКА",
        "items": [
            {"ticker": "IMOEX", "title": "IMOEX", "type": "index", "source": "moex", "exchange": "MOEX"},
            {"ticker": "SBER", "title": "SBER", "type": "share", "source": "moex", "exchange": "MOEX"},
            {"ticker": "GAZP", "title": "GAZP", "type": "share", "source": "moex", "exchange": "MOEX"},
            {"ticker": "CNYRUB_TOM", "title": "CNY/RUB", "type": "currency", "source": "moex", "exchange": "MOEX"},
        ],
    },
    "china": {
        "title": "中国股市 • CN/HK",
        "items": [
            {"ticker": "000001.SS", "title": "上证指数", "type": "index", "source": "yahoo", "exchange": "SSE"},
            {"ticker": "399001.SZ", "title": "深证成指", "type": "index", "source": "yahoo", "exchange": "SZSE"},
            {"ticker": "^HSI", "title": "恒生指数", "type": "index", "source": "yahoo", "exchange": "HKEX"},
            {"ticker": "9988.HK", "title": "阿里.HK", "type": "share", "source": "yahoo", "exchange": "HKEX"},
        ],
    },
    "us": {
        "title": "US MARKETS",
        "items": [
            {"ticker": "^GSPC", "title": "S&P 500", "type": "index", "source": "yahoo", "exchange": "NYSE"},
            {"ticker": "^IXIC", "title": "NASDAQ", "type": "index", "source": "yahoo", "exchange": "NASDAQ"},
            {"ticker": "NVDA", "title": "NVDA", "type": "share", "source": "yahoo", "exchange": "NASDAQ"},
            {"ticker": "AAPL", "title": "AAPL", "type": "share", "source": "yahoo", "exchange": "NASDAQ"},
        ],
    },
    "crypto": {
        "title": "CRYPTO • BINANCE",
        "items": [
            {"ticker": "BTCUSDT", "title": "BTC", "type": "crypto", "source": "binance", "exchange": "BINANCE"},
            {"ticker": "ETHUSDT", "title": "ETH", "type": "crypto", "source": "binance", "exchange": "BINANCE"},
            {"ticker": "SOLUSDT", "title": "SOL", "type": "crypto", "source": "binance", "exchange": "BINANCE"},
            {"ticker": "TONUSDT", "title": "TON", "type": "crypto", "source": "binance", "exchange": "BINANCE"},
        ],
    },
    "global": {
        "title": "GLOBAL MARKETS",
        "items": [
            {"ticker": "IMOEX", "title": "IMOEX", "type": "index", "source": "moex", "exchange": "MOEX"},
            {"ticker": "^GSPC", "title": "S&P 500", "type": "index", "source": "yahoo", "exchange": "NYSE"},
            {"ticker": "000001.SS", "title": "SSE CN", "type": "index", "source": "yahoo", "exchange": "SSE"},
            {"ticker": "BTCUSDT", "title": "BTC", "type": "crypto", "source": "binance", "exchange": "BINANCE"},
        ],
    },
}

BOARD_TICKERS = BOARD_PRESETS["moex"]["items"]

# Биржевой тамагочи
PET_NAME = "МОЭКСИК"

# Язык новостей по умолчанию: "ru" | "zh" | "en" | "all"
DEFAULT_NEWS_LANG = "ru"

# Использовать ли системный прокси/VPN для бирж и RSS
USE_SYSTEM_PROXY = False

# Базовый API Московской биржи
MOEX_ISS_BASE = "http://iss.moex.com/iss"

# Источники новостей по языкам: (название, тип, url)
NEWS_FEEDS_BY_LANG = {
    "ru": [
        ("Коммерсантъ", "rss", "https://www.kommersant.ru/rss/section-economics.xml"),
        ("Ведомости", "rss", "https://www.vedomosti.ru/rss/rubric/economics"),
        ("Лента", "rss", "https://lenta.ru/rss/news/economics"),
        ("Интерфакс", "rss", "https://www.interfax.ru/rss.asp"),
    ],
    "zh": [
        ("新浪财经", "sina_cn", "https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2516&k=&num=15&page=1"),
        ("新浪国际", "sina_cn", "https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2511&k=&num=15&page=1"),
        ("华尔街见闻", "wscn_cn", "https://api-one-wscn.awtmt.com/apiv1/content/lives?channel=global-channel&limit=15"),
    ],
    "en": [
        ("CNBC", "rss", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
        ("MarketWatch", "rss", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ],
}

# Готовые пресеты популярных RSS-лент (добавление в 1 клик в разделе «Источники»)
NEWS_FEED_SUGGESTIONS = [
    {"name": "РБК", "lang": "ru", "url": "https://rssexport.rbc.ru/rbcnews/news/30/full.rss"},
    {"name": "ТАСС", "lang": "ru", "url": "https://tass.ru/rss/v2.xml"},
    {"name": "РИА Новости", "lang": "ru", "url": "https://ria.ru/export/rss2/archive/index.xml"},
    {"name": "Habr", "lang": "ru", "url": "https://habr.com/ru/rss/best/daily/?fl=ru"},
    {"name": "3DNews", "lang": "ru", "url": "https://3dnews.ru/news/rss/"},
    {"name": "CoinDesk", "lang": "en", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/"},
    {"name": "BBC Business", "lang": "en", "url": "https://feeds.bbci.co.uk/news/business/rss.xml"},
    {"name": "TechCrunch", "lang": "en", "url": "https://techcrunch.com/feed/"},
    {"name": "Yahoo Finance", "lang": "en", "url": "https://finance.yahoo.com/news/rssindex"},
]

# Обратная совместимость
RSS_FEEDS = [(name, url) for name, kind, url in NEWS_FEEDS_BY_LANG["ru"] if kind == "rss"]

# Насколько короткую выжимку показывать на экране 240x240
MAX_TITLE_CHARS = 78
MAX_SUMMARY_CHARS = 155
MAX_TITLE_CHARS_ZH = 34
MAX_SUMMARY_CHARS_ZH = 64

# HTTP-таймауты (в секундах)
HTTP_TIMEOUT = 10
UPLOAD_TIMEOUT = 45
