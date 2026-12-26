"""Получение экономических новостей (RU, ZH китайский, EN английский), выжимка и загрузка фото."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
import html
import io
import json
import logging
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from PIL import Image
import requests

import config
from paths import app_dir

logger = logging.getLogger(__name__)

STATE_FILE = app_dir() / "state.json"
MAX_SEEN_IDS = 180

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
    )
}


@dataclass
class NewsItem:
    item_id: str
    source: str
    title: str
    summary: str
    published: str
    image_url: str | None = None
    image_bytes: bytes | None = None
    sentiment: str = "neutral"   # "positive" | "negative" | "neutral"
    lang: str = "ru"             # "ru" | "zh" | "en"


POS_KEYWORDS = (
    # RU
    "вырос", "выросл", "рост", "рекорд", "прибыл", "укрепил", "снизил инфляц",
    "одобрил", "увеличил", "поддержал", "повысил прогноз", "дивиденд", "восстанов",
    "ускорил", "профицит", "подорож", "плюс",
    # EN
    "surge", "rally", "gain", "rise", "jump", "profit", "beat", "record high",
    "upgrade", "rebound", "growth", "bull", "boost", "soar",
    # ZH
    "上涨", "大涨", "新高", "利好", "增长", "反弹", "盈利", "超预期", "回暖", "走强", "突破", "扩张", "翻倍",
)
NEG_KEYWORDS = (
    # RU
    "упал", "падени", "снизил", "обвал", "убыток", "штраф", "санкц", "риск",
    "ужесточил", "инфляц", "кризис", "дефицит", "замедлил", "подешев", "сократ",
    "ослаб", "запрет", "долг", "банкрот", "отток",
    # EN
    "drop", "fall", "plunge", "loss", "crash", "inflation", "tariff", "sanction",
    "recession", "cut", "decline", "slump", "fear", "risk", "selloff", "deficit",
    # ZH
    "下跌", "大跌", "暴跌", "利空", "亏损", "罚款", "重罚", "造假", "风险", "下滑", "承压", "收窄", "抛售", "退市", "违规",
)


def classify_sentiment(text: str) -> str:
    """Оценка тональности экономической новости (RU / EN / ZH)."""
    low = text.lower()
    pos = sum(1 for kw in POS_KEYWORDS if kw in low)
    neg = sum(1 for kw in NEG_KEYWORDS if kw in low)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def _strip_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _shorten_smart(text: str, max_chars: int, lang: str = "ru") -> str:
    """Короткая выжимка по границе предложения или слова (с поддержкой китайского CJK)."""
    text = text.strip()
    if len(text) <= max_chars:
        return text

    if lang == "zh":
        # В китайском предложения заканчиваются на 。！？ и нет пробелов между словами
        parts = re.split(r"(?<=[。！？])", text)
        acc = ""
        for part in parts:
            if len(acc) + len(part) <= max_chars:
                acc += part
            else:
                break
        if acc and len(acc) >= max(14, int(max_chars * 0.45)):
            return acc
        return text[: max_chars - 1].rstrip("，、；：—-") + "…"

    sentences = re.split(r"(?<=[.!?])\s+", text)
    acc = ""
    for sent in sentences:
        candidate = f"{acc} {sent}".strip()
        if len(candidate) <= max_chars:
            acc = candidate
        else:
            break
    if acc and len(acc) >= max(45, int(max_chars * 0.45)):
        return acc

    cut = text[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-—")
    if not cut:
        cut = text[: max_chars - 1]
    return cut + "…"


def _extract_image_url(item: ET.Element, raw_desc: str) -> str | None:
    for enc in item.findall("enclosure"):
        url = enc.attrib.get("url")
        enc_type = enc.attrib.get("type", "")
        if url and (enc_type.startswith("image/") or re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I)):
            return url

    for elem in item.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag in ("content", "thumbnail"):
            url = elem.attrib.get("url")
            mtype = elem.attrib.get("type", "")
            if url and (not mtype or mtype.startswith("image/")):
                if re.search(r"\.(jpe?g|png|webp)(\?|$)", url, re.I) or "image" in mtype:
                    return url

    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw_desc or "", re.I)
    if match:
        return html.unescape(match.group(1))
    return None


def _format_pub_time(raw_date: str | None) -> str:
    if not raw_date:
        return datetime.now().strftime("%H:%M")
    try:
        dt = parsedate_to_datetime(raw_date)
        return dt.astimezone().strftime("%H:%M")
    except (TypeError, ValueError):
        return datetime.now().strftime("%H:%M")


def _load_seen() -> list[str]:
    if not STATE_FILE.exists():
        return []
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        seen = data.get("seen_news", [])
        return seen if isinstance(seen, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_seen(seen: list[str]) -> None:
    trimmed = seen[-MAX_SEEN_IDS:]
    try:
        STATE_FILE.write_text(
            json.dumps({"seen_news": trimmed}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("Не удалось сохранить state.json: %s", exc)


def _make_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = config.USE_SYSTEM_PROXY
    s.headers.update(HEADERS)
    return s


def _download_image(url: str) -> bytes | None:
    try:
        if url.startswith("//"):
            url = "https:" + url
        resp = _make_session().get(url, timeout=config.HTTP_TIMEOUT)
        resp.raise_for_status()
        with Image.open(io.BytesIO(resp.content)) as im:
            w, h = im.size
            im.verify()
            # Отсекаем совсем крошечные иконки/заглушки (меньше 120px)
            if w < 120 or h < 120:
                return None
        return resp.content
    except Exception as exc:
        logger.warning("Не удалось скачать картинку %s: %s", url, exc)
        return None


def _parse_feed(source: str, url: str, lang: str = "ru") -> list[NewsItem]:
    resp = _make_session().get(url, timeout=config.HTTP_TIMEOUT)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)

    max_t = config.MAX_TITLE_CHARS_ZH if lang == "zh" else config.MAX_TITLE_CHARS
    max_s = config.MAX_SUMMARY_CHARS_ZH if lang == "zh" else config.MAX_SUMMARY_CHARS

    items: list[NewsItem] = []
    # Поддерживаем стандартный RSS (<item>) и Atom (<entry>) с любым XML namespace
    rss_nodes = root.findall(".//item")
    if rss_nodes:
        for elem in rss_nodes:
            title_raw = elem.findtext("title") or ""
            desc_raw = elem.findtext("description") or ""
            guid = elem.findtext("guid") or elem.findtext("link") or title_raw
            pub_raw = elem.findtext("pubDate")

            title = _strip_html(title_raw)
            desc = _strip_html(desc_raw)
            if not title:
                continue

            if desc.lower().startswith(title.lower()[:30]):
                desc = desc[len(title) :].lstrip(" .:-—：")

            short_title = _shorten_smart(title, max_t, lang=lang)
            short_summary = _shorten_smart(desc, max_s, lang=lang) if desc else ""
            items.append(
                NewsItem(
                    item_id=f"{lang}:{source}:{guid}",
                    source=source,
                    title=short_title,
                    summary=short_summary,
                    published=_format_pub_time(pub_raw),
                    image_url=_extract_image_url(elem, desc_raw),
                    sentiment=classify_sentiment(f"{title} {desc}"),
                    lang=lang,
                )
            )
        return items

    # Atom (<entry>) fallback
    for elem in root.iter():
        if elem.tag.split("}")[-1].lower() != "entry":
            continue
        title_raw = desc_raw = guid = pub_raw = ""
        for ch in elem:
            ctag = ch.tag.split("}")[-1].lower()
            if ctag == "title" and ch.text:
                title_raw = ch.text
            elif ctag in ("summary", "content") and ch.text and not desc_raw:
                desc_raw = ch.text
            elif ctag == "id" and ch.text:
                guid = ch.text
            elif ctag in ("updated", "published") and ch.text and not pub_raw:
                pub_raw = ch.text
        title = _strip_html(title_raw)
        desc = _strip_html(desc_raw)
        if not title:
            continue
        if desc.lower().startswith(title.lower()[:30]):
            desc = desc[len(title) :].lstrip(" .:-—：")
        pub_hhmm = pub_raw[11:16] if len(pub_raw) >= 16 and pub_raw[10] in ("T", " ") else _format_pub_time(pub_raw)
        items.append(
            NewsItem(
                item_id=f"{lang}:{source}:{guid or title}",
                source=source,
                title=_shorten_smart(title, max_t, lang=lang),
                summary=_shorten_smart(desc, max_s, lang=lang) if desc else "",
                published=pub_hhmm,
                image_url=_extract_image_url(elem, desc_raw),
                sentiment=classify_sentiment(f"{title} {desc}"),
                lang=lang,
            )
        )
    return items


def _parse_sina_cn(source: str, url: str) -> list[NewsItem]:
    """Парсер китайской финансовой ленты 新浪财经 (Sina Finance JSON)."""
    resp = _make_session().get(url, timeout=config.HTTP_TIMEOUT)
    resp.raise_for_status()
    rows = resp.json().get("result", {}).get("data") or []
    items: list[NewsItem] = []
    for row in rows:
        title = _strip_html(row.get("title") or "")
        if not title:
            continue
        intro = _strip_html(row.get("intro") or row.get("summary") or "")
        intro = re.sub(r"^来源[：:]\s*\S+\s*", "", intro)
        ctime = row.get("ctime")
        try:
            pub = datetime.fromtimestamp(int(ctime)).strftime("%H:%M")
        except (TypeError, ValueError):
            pub = datetime.now().strftime("%H:%M")

        img_url = None
        images = row.get("images")
        if isinstance(images, list) and images:
            first = images[0]
            if isinstance(first, dict):
                img_url = first.get("u")
        if not img_url and isinstance(row.get("img"), dict):
            cand = row["img"].get("u")
            if cand and "wx_poster" not in cand:
                img_url = cand

        items.append(
            NewsItem(
                item_id=f"zh:{source}:{row.get('docid') or title}",
                source=source,
                title=_shorten_smart(title, config.MAX_TITLE_CHARS_ZH, lang="zh"),
                summary=_shorten_smart(intro, config.MAX_SUMMARY_CHARS_ZH, lang="zh") if intro else "",
                published=pub,
                image_url=img_url,
                sentiment=classify_sentiment(f"{title} {intro}"),
                lang="zh",
            )
        )
    return items


def _parse_wscn_cn(source: str, url: str) -> list[NewsItem]:
    """Парсер китайской ленты молний 华尔街见闻 (WallstreetCN JSON)."""
    resp = _make_session().get(url, timeout=config.HTTP_TIMEOUT)
    resp.raise_for_status()
    rows = resp.json().get("data", {}).get("items") or []
    items: list[NewsItem] = []
    for row in rows:
        raw_text = _strip_html(row.get("content_text") or row.get("content") or "")
        raw_title = _strip_html(row.get("title") or "")
        if not raw_title and not raw_text:
            continue
        if not raw_title:
            # Берём первое предложение как заголовок, остальное — в выжимку
            parts = re.split(r"(?<=[。！？])", raw_text, maxsplit=1)
            raw_title = parts[0]
            raw_text = parts[1].strip() if len(parts) > 1 else ""
        try:
            pub = datetime.fromtimestamp(int(row.get("display_time", 0))).strftime("%H:%M")
        except (TypeError, ValueError):
            pub = datetime.now().strftime("%H:%M")

        img_url = None
        imgs = row.get("images") or row.get("cover_images") or []
        if isinstance(imgs, list) and imgs:
            first = imgs[0]
            img_url = first.get("uri") if isinstance(first, dict) else (first if isinstance(first, str) else None)

        items.append(
            NewsItem(
                item_id=f"zh:{source}:{row.get('id') or raw_title}",
                source=source,
                title=_shorten_smart(raw_title, config.MAX_TITLE_CHARS_ZH, lang="zh"),
                summary=_shorten_smart(raw_text, config.MAX_SUMMARY_CHARS_ZH, lang="zh") if raw_text else "",
                published=pub,
                image_url=img_url,
                sentiment=classify_sentiment(f"{raw_title} {raw_text}"),
                lang="zh",
            )
        )
    return items


def _parse_keywords(raw: str) -> list[str]:
    return [part.strip().lower() for part in re.split(r"[,;\n]+", raw or "") if part.strip()]


def _matches_filters(item: NewsItem, include_kw: list[str], exclude_kw: list[str]) -> bool:
    haystack = f"{item.title} {item.summary}".lower()
    if exclude_kw and any(kw in haystack for kw in exclude_kw):
        return False
    if include_kw and not any(kw in haystack for kw in include_kw):
        return False
    return True


def test_single_feed(name: str, url: str, lang: str = "ru") -> dict:
    """Проверяет произвольную RSS/Atom ленту и возвращает количество записей и свежий заголовок."""
    import time as _t
    t0 = _t.perf_counter()
    try:
        items = _parse_feed(name or "RSS", url.strip(), lang=lang)
        ms = int((_t.perf_counter() - t0) * 1000)
        if not items:
            return {"ok": False, "ms": ms, "count": 0, "detail": "Лента открылась, но записей RSS/Atom не найдено"}
        return {
            "ok": True,
            "ms": ms,
            "count": len(items),
            "detail": f"Получено {len(items)} шт. • «{items[0].title[:62]}»",
        }
    except Exception as exc:
        return {"ok": False, "ms": int((_t.perf_counter() - t0) * 1000), "count": 0, "detail": str(exc)[:110]}


def fetch_next_news(
    mark_seen: bool = True,
    lang: str = config.DEFAULT_NEWS_LANG,
    include_keywords: str = "",
    exclude_keywords: str = "",
    disabled_feeds: list[str] | None = None,
    custom_feeds: list[dict] | None = None,
) -> NewsItem | None:
    """Возвращает свежую новость из включённых встроенных и пользовательских RSS/Atom лент."""
    seen = _load_seen()
    seen_set = set(seen)
    include_kw = _parse_keywords(include_keywords)
    exclude_kw = _parse_keywords(exclude_keywords)
    disabled_set = set(disabled_feeds or [])

    langs = ["ru", "zh", "en"] if lang == "all" else ([lang] if lang in config.NEWS_FEEDS_BY_LANG else ["ru"])
    candidates: list[NewsItem] = []
    slice_limit = 30 if (include_kw or exclude_kw) else 10

    # 1. Встроенные источники (с учётом выключенных пользователем)
    for lg in langs:
        for source, kind, url in config.NEWS_FEEDS_BY_LANG.get(lg, []):
            feed_id = f"{lg}:{source}"
            if feed_id in disabled_set:
                continue
            try:
                if kind == "sina_cn":
                    feed_items = _parse_sina_cn(source, url)
                elif kind == "wscn_cn":
                    feed_items = _parse_wscn_cn(source, url)
                else:
                    feed_items = _parse_feed(source, url, lang=lg)
                logger.info("Новости [%s] %s: получено %d", lg.upper(), source, len(feed_items))
                candidates.extend(feed_items[:slice_limit])
            except Exception as exc:
                logger.warning("Ошибка ленты %s (%s): %s", source, url, exc)

    # 2. Пользовательские RSS/Atom источники
    for cf in (custom_feeds or []):
        if not isinstance(cf, dict) or not cf.get("enabled", True):
            continue
        c_lang = str(cf.get("lang", "ru"))
        if lang != "all" and c_lang != lang:
            continue
        c_name = str(cf.get("name", "RSS")).strip() or "RSS"
        c_url = str(cf.get("url", "")).strip()
        if not c_url.startswith(("http://", "https://")):
            continue
        try:
            feed_items = _parse_feed(c_name, c_url, lang=c_lang)
            logger.info("Пользовательская лента [%s] %s: получено %d", c_lang.upper(), c_name, len(feed_items))
            candidates.extend(feed_items[:slice_limit])
        except Exception as exc:
            logger.warning("Ошибка пользовательской ленты %s (%s): %s", c_name, c_url, exc)

    if not candidates:
        return None

    if include_kw or exclude_kw:
        filtered = [item for item in candidates if _matches_filters(item, include_kw, exclude_kw)]
        if filtered:
            candidates = filtered
        elif include_kw:
            logger.info("Нет новостей по фильтру (%s) — показываю общую ленту", include_keywords)
            if exclude_kw:
                candidates = [i for i in candidates if _matches_filters(i, [], exclude_kw)] or candidates

    unseen = [item for item in candidates if item.item_id not in seen_set]
    pool = unseen if unseen else candidates

    ordered = (
        [i for i in pool if i.image_url and i.summary]
        + [i for i in pool if i.image_url and not i.summary]
        + [i for i in pool if not i.image_url and i.summary]
        + pool
    )

    chosen: NewsItem | None = None
    attempts = 0
    for cand in ordered:
        if cand.image_url and attempts < 5:
            attempts += 1
            img_data = _download_image(cand.image_url)
            if img_data:
                cand.image_bytes = img_data
                chosen = cand
                break
            continue
        if not cand.image_url:
            chosen = cand
            break

    if chosen is None:
        chosen = ordered[0]

    if mark_seen and chosen.item_id not in seen_set:
        seen.append(chosen.item_id)
        _save_seen(seen)

    return chosen


def mock_news_item(lang: str = "ru") -> NewsItem:
    """Тестовая новость для режима --preview --mock."""
    if lang == "zh":
        return NewsItem(
            item_id="mock:zh:1",
            source="新浪财经",
            title="央行维持贷款市场报价利率不变，A股科技板块领涨",
            summary="市场流动性保持充裕，沪指放量上涨，外资净流入创本月新高。",
            published=datetime.now().strftime("%H:%M"),
            sentiment="positive",
            lang="zh",
        )
    if lang == "en":
        return NewsItem(
            item_id="mock:en:1",
            source="CNBC",
            title="S&P 500 hits record high as tech stocks rally",
            summary="Investors cheered cooling inflation data and strong semiconductor earnings.",
            published=datetime.now().strftime("%H:%M"),
            sentiment="positive",
            lang="en",
        )
    return NewsItem(
        item_id="mock:ru:1",
        source="Коммерсантъ",
        title="ЦБ сохранил ключевую ставку на прежнем уровне",
        summary=(
            "Регулятор отметил замедление темпов кредитования и устойчивость "
            "внутреннего спроса."
        ),
        published=datetime.now().strftime("%H:%M"),
        sentiment="neutral",
        lang="ru",
    )
