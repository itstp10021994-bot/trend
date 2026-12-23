"""Các bộ đọc nguồn. Mỗi hàm trả dữ liệu thô hoặc ném lỗi; không tự bịa số liệu."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

VN = timezone(timedelta(hours=7))
UA = "edu-trends-dashboard/1.0 (scheduled public-data collector)"


def fetch(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
            wait = e.headers.get("Retry-After", "")
            if wait.isdigit():
                time.sleep(min(int(wait) + 1, 60))
                continue
        except (urllib.error.URLError, TimeoutError):
            if i == tries - 1:
                raise
        time.sleep(3 * 2 ** i)


def _local(el):
    return el.tag.rsplit("}", 1)[-1]


def _child(el, name):
    for c in el:
        if _local(c) == name:
            return (c.text or "").strip()
    return ""


def _iso(pubdate):
    d = parsedate_to_datetime(pubdate)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(VN).isoformat(timespec="minutes")


def parse_news(xml, default_source=None):
    out = []
    for it in ET.fromstring(xml).iter("item"):
        title, link, pub = _child(it, "title"), _child(it, "link"), _child(it, "pubDate")
        source = default_source or _child(it, "source")
        if not default_source and source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        if not (title and link.startswith("http") and pub):
            continue
        try:
            out.append({"title": title, "url": link, "at": _iso(pub), "source": source or "Khác"})
        except (TypeError, ValueError):
            continue
    return out


NEWS_CAP = 100


def google_news(keywords, start, end):
    """Tin có từ khoá trong khoảng [start, end), kèm số truy vấn vẫn bị cắt bớt.

    Google trả tối đa 100 tin mỗi truy vấn. Khi chạm trần thì chia nhỏ theo ngày rồi theo từ khoá,
    nếu không những ngày nhiều tin sẽ bị đếm thiếu và làm méo xu hướng.
    """
    items = _google_news_once(keywords, start, end)
    if len(items) < NEWS_CAP:
        return items, 0
    span = (end - start).days
    if span > 1:
        mid = start + timedelta(days=span // 2)
        parts = [(keywords, start, mid), (keywords, mid, end)]
    elif len(keywords) > 1:
        half = len(keywords) // 2
        parts = [(keywords[:half], start, end), (keywords[half:], start, end)]
    else:
        return items, 1
    capped = 0
    for part in parts:
        more, c = google_news(*part)
        items += more
        capped += c
    return items, capped


def _google_news_once(keywords, start, end):
    terms = " OR ".join(f'"{k}"' for k in keywords)
    q = f"({terms}) after:{start} before:{end}"
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q, "hl": "vi", "gl": "VN", "ceid": "VN:vi"})
    return parse_news(fetch(url))


def press_feed(feed):
    return parse_news(fetch(feed["url"]), feed["name"])


def parse_trends(xml):
    out = []
    for it in ET.fromstring(xml).iter("item"):
        news = [{"title": _child(n, "news_item_title"), "url": _child(n, "news_item_url"),
                 "source": _child(n, "news_item_source")} for n in it if _local(n) == "news_item"]
        traffic = _child(it, "approx_traffic")
        digits = re.sub(r"\D", "", traffic)
        out.append({"term": _child(it, "title"), "traffic": int(digits) if digits else 0,
                    "traffic_label": traffic, "at": _iso(_child(it, "pubDate")), "news": news})
    return out


def google_trends(place=""):
    """Từ khóa đang được tìm nhiều ở Việt Nam, hoặc ở một tỉnh, thành (mã ISO 3166-2, ví dụ SG)."""
    return parse_trends(fetch("https://trends.google.com/trending/rss?geo=VN" + (f"-{place}" if place else "")))


def wikipedia(article, start, end):
    """Lượt xem mỗi ngày của người đọc thật (agent=user) trên Wikipedia tiếng Việt. None nếu không có bài."""
    slug = urllib.parse.quote(article.replace(" ", "_"), safe="")
    url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/vi.wikipedia/all-access/user/"
           f"{slug}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    try:
        items = json.loads(fetch(url))["items"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    return {f"{i['timestamp'][:4]}-{i['timestamp'][4:6]}-{i['timestamp'][6:8]}": i["views"] for i in items}


def google_suggest(seed):
    url = "https://suggestqueries.google.com/complete/search?" + urllib.parse.urlencode(
        {"client": "firefox", "hl": "vi", "gl": "vn", "ie": "utf-8", "oe": "utf-8", "q": seed})
    return [s for s in json.loads(fetch(url).decode("utf-8"))[1] if s != seed]


def parse_channel(xml):
    """Feed Atom công khai của một kênh YouTube: 15 video mới nhất kèm lượt xem."""
    out = []
    for e in ET.fromstring(xml).iter("{http://www.w3.org/2005/Atom}entry"):
        views = next((int(s.get("views", 0)) for s in e.iter() if _local(s) == "statistics"), 0)
        author = next((_child(a, "name") for a in e if _local(a) == "author"), "")
        out.append({"id": _child(e, "videoId"), "title": _child(e, "title"), "channel": author,
                    "at": _vn(_child(e, "published")), "views": views})
    return [v for v in out if v["id"]]


def youtube_channel(channel_id):
    return parse_channel(fetch("https://www.youtube.com/feeds/videos.xml?channel_id=" + channel_id))


def _vn(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(VN).isoformat(timespec="minutes")


def parse_apps(raw):
    out = []
    for i, e in enumerate(json.loads(raw)["feed"].get("entry", []), 1):
        link = e["link"][0] if isinstance(e["link"], list) else e["link"]
        out.append({"rank": i, "id": e["id"]["attributes"]["im:id"], "name": e["im:name"]["label"],
                    "developer": e["im:artist"]["label"], "url": link["attributes"]["href"]})
    return out


def app_store():
    """Ứng dụng miễn phí được tải nhiều nhất mục Giáo dục (6017), App Store Việt Nam."""
    return parse_apps(fetch("https://itunes.apple.com/vn/rss/topfreeapplications/limit=50/genre=6017/json"))


EDUCATION = "27"  # danh mục Giáo dục của YouTube; bỏ lọc này thì vlog, phim hài, truyện chiếm hết bảng


def youtube_search(topic, key, days=30):
    """Video danh mục Giáo dục nhiều lượt xem nhất về chủ đề, đăng trong `days` ngày qua (YouTube Data API v3)."""
    base = "https://www.googleapis.com/youtube/v3/"
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = json.loads(fetch(base + "search?" + urllib.parse.urlencode({
        "part": "id", "type": "video", "videoCategoryId": EDUCATION, "order": "viewCount", "maxResults": 50, "regionCode": "VN",
        "relevanceLanguage": "vi", "publishedAfter": after, "q": "|".join(topic["keywords"][:6]), "key": key})))
    ids = [i["id"]["videoId"] for i in found.get("items", [])]
    return _video_details(ids, key)


def youtube_channel_api(channel_id, key):
    """15 video mới nhất của kênh qua API chính thức, dùng khi feed công khai bị chặn."""
    # Danh sách "video đã tải lên" của kênh UCxxx có mã UUxxx.
    found = json.loads(fetch("https://www.googleapis.com/youtube/v3/playlistItems?" + urllib.parse.urlencode(
        {"part": "contentDetails", "playlistId": "UU" + channel_id[2:], "maxResults": 15, "key": key})))
    return _video_details([i["contentDetails"]["videoId"] for i in found.get("items", [])], key)


def _video_details(ids, key):
    if not ids:
        return []
    base = "https://www.googleapis.com/youtube/v3/"
    detail = json.loads(fetch(base + "videos?" + urllib.parse.urlencode(
        {"part": "snippet,statistics", "id": ",".join(ids), "key": key})))
    return [{"id": v["id"], "title": v["snippet"]["title"], "channel": v["snippet"]["channelTitle"],
             "at": _vn(v["snippet"]["publishedAt"]), "views": int(v["statistics"].get("viewCount", 0))}
            for v in detail.get("items", [])]
