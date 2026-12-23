import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
import sources  # noqa: E402
from text import Classifier, is_vietnamese, title_key  # noqa: E402

CLS = Classifier(json.loads((ROOT / "collector/config.json").read_text("utf-8")))


class TextTest(unittest.TestCase):
    def test_match_topics(self):
        self.assertEqual(CLS.match("Điểm chuẩn đại học tăng, học phí cũng tăng")[0], ["tuyen-sinh", "hoc-phi"])

    def test_word_boundary(self):
        self.assertEqual(CLS.match("Hệ thống system mới của thành phố")[0], [])

    def test_ambiguous_needs_context(self):
        self.assertEqual(CLS.match("Ngân hàng đẩy mạnh chuyển đổi số")[0], [])
        self.assertEqual(CLS.match("Trường học đẩy mạnh chuyển đổi số")[0], ["cong-nghe"])

    def test_decomposed_unicode(self):
        import unicodedata
        self.assertEqual(CLS.match(unicodedata.normalize("NFD", "Học phí mới"))[0], ["hoc-phi"])

    def test_language(self):
        self.assertTrue(is_vietnamese("Học phí mới"))
        self.assertFalse(is_vietnamese("Stem på de 10 beste begivenhetene"))

    def test_title_key(self):
        self.assertEqual(title_key("Học phí: tăng?"), title_key("học phí  tăng"))


class ParseTest(unittest.TestCase):
    def test_google_news(self):
        xml = """<rss><channel><item><title>Học phí tăng - Báo A</title><link>https://x/1</link>
        <pubDate>Mon, 21 Dec 2026 20:00:00 GMT</pubDate><source url="https://a">Báo A</source></item></channel></rss>"""
        a, = sources.parse_news(xml)
        self.assertEqual((a["title"], a["source"]), ("Học phí tăng", "Báo A"))
        self.assertTrue(a["at"].startswith("2026-12-22T03:00"))  # đổi sang giờ Việt Nam

    def test_trends(self):
        xml = """<rss xmlns:ht="https://trends.google.com/trending/rss"><channel><item><title>điểm thi</title>
        <ht:approx_traffic>2.000+</ht:approx_traffic><pubDate>Mon, 21 Dec 2026 10:00:00 -0800</pubDate>
        <ht:news_item><ht:news_item_title>Tin</ht:news_item_title></ht:news_item></item></channel></rss>"""
        t, = sources.parse_trends(xml)
        self.assertEqual((t["traffic"], t["news"][0]["title"]), (2000, "Tin"))

    def test_youtube_channel(self):
        xml = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"
        xmlns:media="http://search.yahoo.com/mrss/"><entry><yt:videoId>abc</yt:videoId><title>Đề thi</title>
        <author><name>Kênh A</name></author><published>2026-12-21T20:00:00+00:00</published><media:group>
        <media:community><media:statistics views="1234"/></media:community></media:group></entry></feed>"""
        v, = sources.parse_channel(xml)
        self.assertEqual((v["id"], v["channel"], v["views"], v["at"]),
                         ("abc", "Kênh A", 1234, "2026-12-22T03:00+07:00"))

    def test_trends_by_place(self):
        import collect
        from unittest import mock
        saved = {}

        def fake(place=""):
            t = {"term": "học phí", "traffic": 200 if place else 500, "news": [], "at": ""}
            return [t] if place in ("", "SG") else []
        run = collect.Run.__new__(collect.Run)
        run.cfg = {"trend_places": {"SG": "TP.HCM", "HN": "Hà Nội"}}
        run.now = collect.datetime.fromisoformat("2026-12-23T10:00:00+07:00")
        run.cls, run.record = mock.Mock(is_education=lambda s: True), mock.Mock()
        with mock.patch.object(sources, "google_trends", fake), mock.patch.object(collect.time, "sleep"), \
                mock.patch.object(collect, "load", lambda n, d: d), mock.patch.object(collect, "save", saved.__setitem__):
            run.trends()
        t, = saved["trends.json"]["education"].values()
        self.assertEqual((t["traffic"], t["places"]), (500, ["Cả nước", "TP.HCM"]))
        self.assertEqual(len(saved["trends.json"]["hcm"]), 1)

    def test_youtube_channel_api(self):
        from unittest import mock
        urls = []

        def fake(url):
            urls.append(url)
            if "playlistItems" in url:
                return b'{"items":[{"contentDetails":{"videoId":"abc"}}]}'
            return b"""{"items":[{"id":"abc","snippet":{"title":"T","channelTitle":"C",
                "publishedAt":"2026-12-21T20:00:00Z"},"statistics":{"viewCount":"7"}}]}"""
        with mock.patch.object(sources, "fetch", fake):
            v, = sources.youtube_channel_api("UCxyz", "k")
        self.assertIn("playlistId=UUxyz", urls[0])
        self.assertEqual((v["id"], v["views"]), ("abc", 7))

    def test_app_store(self):
        raw = json.dumps({"feed": {"entry": [{"im:name": {"label": "App"}, "im:artist": {"label": "Dev"},
              "link": {"attributes": {"href": "https://x"}}, "id": {"attributes": {"im:id": "9"}}}]}})
        self.assertEqual(sources.parse_apps(raw)[0]["rank"], 1)

    def test_google_news_splits_when_capped(self):
        from datetime import date
        from unittest import mock
        calls = []

        def fake(kws, start, end):
            calls.append((kws, (end - start).days))
            return [{}] * (100 if (end - start).days > 1 or len(kws) > 1 else 5)
        with mock.patch.object(sources, "_google_news_once", fake):
            _, capped = sources.google_news(["a", "b"], date(2026, 1, 1), date(2026, 1, 3))
        self.assertEqual(capped, 0)
        self.assertEqual(sum(1 for k, d in calls if len(k) == 1 and d == 1), 4)


if __name__ == "__main__":
    unittest.main()
