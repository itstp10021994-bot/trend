"""Thu thập mọi nguồn, cập nhật kho lịch sử trong data/ và xuất site/data/dashboard.json.

Một nguồn lỗi không làm hỏng các nguồn khác: dữ liệu cũ được giữ và lỗi hiện trên dashboard.
"""
import json
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path

import sources
from sources import VN
from text import Classifier, is_vietnamese, norm, title_key

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data"
OUT = ROOT / "site" / "data" / "dashboard.json"


def load(name, default):
    p = STATE / name
    return json.loads(p.read_text("utf-8")) if p.exists() else default


def save(name, value):
    (STATE / name).write_text(json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n", "utf-8")


def load_articles():
    p = STATE / "articles.jsonl"
    rows = [json.loads(l) for l in p.read_text("utf-8").splitlines()] if p.exists() else []
    return {title_key(a["title"]): a for a in rows}


def save_articles(articles):
    rows = sorted(articles.values(), key=lambda a: (a["at"], a["title"]))
    (STATE / "articles.jsonl").write_text(
        "".join(json.dumps(a, ensure_ascii=False, sort_keys=True) + "\n" for a in rows), "utf-8")


def error_text(e):
    """Mô tả lỗi ngắn, không kèm URL (URL YouTube chứa khoá API)."""
    code = getattr(e, "code", None)
    return f"HTTP {code}" if code else type(e).__name__


class Run:
    def __init__(self, config, now):
        self.cfg, self.now, self.today = config, now, now.date()
        self.cls = Classifier(config)
        feeds = {"press:" + f["name"] for f in config["press_feeds"]}
        self.status = {k: v for k, v in load("status.json", {}).items() if not k.startswith("press:") or k in feeds}
        self.articles = load_articles()
        self.videos = load("videos.json", {})

    def record(self, sid, ok, detail, state=None):
        prev = self.status.get(sid, {})
        self.status[sid] = {"ok": ok, "state": state or ("ok" if ok else "error"), "detail": detail,
                            "last_success": self.now.isoformat(timespec="minutes") if ok else prev.get("last_success")}
        print(f"[{'OK' if ok else 'LỖI'}] {sid}: {detail}")

    def add(self, items):
        """Chỉ giữ tin có từ khoá ngay trong tiêu đề, để số đếm có nghĩa rõ ràng."""
        new = 0
        for a in items:
            key = title_key(a["title"])
            if key and key not in self.articles and is_vietnamese(a["title"]) and self.cls.match(a["title"])[0]:
                self.articles[key] = a
                new += 1
        return new

    def google_news(self):
        done = load("news_windows.json", {})
        step = self.cfg["news_backfill_window_days"]
        tomorrow = self.today + timedelta(days=1)
        first = date.fromisoformat(done["first"]) if done.get("first") else \
            self.today - timedelta(days=self.cfg["news_history_days"])
        # Các cửa sổ đã đóng chỉ tải một lần; vài ngày gần nhất luôn được tải lại.
        finished = set(done.get("finished", []))
        jobs = []
        start = first
        while start < tomorrow:
            end = min(start + timedelta(days=step), tomorrow)
            jobs += [(f"{start}/{t['id']}", t["keywords"], start, end) for t in self.cfg["topics"]
                     if f"{start}/{t['id']}" not in finished]
            start = end
        ok = failed = new = capped = 0
        last_err = ""
        with ThreadPoolExecutor(6) as pool:
            futures = {pool.submit(sources.google_news, *job[1:]): job for job in jobs}
            for f in as_completed(futures):
                wid, _, _, end = futures[f]
                try:
                    items, cut = f.result()
                except Exception as e:
                    failed += 1
                    last_err = error_text(e)
                    if failed >= 12 and not ok:
                        pool.shutdown(cancel_futures=True)
                        break
                    continue
                new += self.add(items)
                capped += cut
                ok += 1
                if end <= self.today - timedelta(days=1):
                    finished.add(wid)
        oldest = str(self.today - timedelta(days=self.cfg["keep_days"]))
        save_articles(self.articles)  # lưu tin trước khi đánh dấu khoảng ngày đã tải xong
        save("news_windows.json", {"first": str(first), "finished": sorted(w for w in finished if w >= oldest)})
        detail = f"{new} tin mới, {ok}/{len(jobs)} khoảng thời gian"
        if capped:
            detail += f", {capped} truy vấn vẫn chạm trần 100 tin"
        if failed:
            detail += f", {failed} lỗi ({last_err})"
        self.record("google_news", ok > 0, detail)

    def press(self):
        for f in self.cfg["press_feeds"]:
            sid = "press:" + f["name"]
            try:
                items = sources.press_feed(f)
                self.record(sid, bool(items), f"{len(items)} tin trong RSS, {self.add(items)} tin mới")
            except Exception as e:
                self.record(sid, False, error_text(e))

    def trends(self):
        try:
            current = sources.google_trends()
        except Exception as e:
            return self.record("google_trends", False, error_text(e))
        # Danh sách cả nước chỉ có khoảng 10 từ; danh sách từng tỉnh có thêm từ khóa địa phương, từ 100 lượt.
        local, failed = {}, 0
        for code, place in self.cfg["trend_places"].items():
            time.sleep(0.5)
            try:
                local[place] = sources.google_trends(code)
            except Exception:
                failed += 1
        stamp = self.now.isoformat(timespec="minutes")
        store = load("trends.json", {"current": [], "education": {}})
        store["hcm"] = local.get("TP.HCM", store.get("hcm", []))
        for place, t in [("Cả nước", t) for t in current] + [(p, t) for p, ts in local.items() for t in ts]:
            t["education"] = self.cls.is_education(" . ".join([t["term"]] + [n["title"] for n in t["news"]]))
            t["news"] = t["news"][:1]
            if t["education"]:
                old = store["education"].get(norm(t["term"]), {})
                store["education"][norm(t["term"])] = {
                    **t, "first_seen": old.get("first_seen", stamp), "last_seen": stamp,
                    # Không cộng các nơi: lượt cả nước đã gồm lượt của tỉnh.
                    "traffic": max(t["traffic"], old.get("traffic", 0)),
                    "places": sorted({*old.get("places", []), place})}
        cutoff = (self.now - timedelta(days=30)).isoformat()
        store["education"] = {k: v for k, v in store["education"].items() if v["last_seen"] >= cutoff}
        store["current"] = current
        save("trends.json", store)
        seen = {norm(t["term"]): t["education"] for ts in (current, *local.values()) for t in ts}
        self.record("google_trends", True, f"{len(seen)} từ khóa ở cả nước và {len(local)} tỉnh, thành, "
                    f"{sum(seen.values())} về giáo dục" + (f", {failed} tỉnh lỗi" if failed else ""))

    def wikipedia(self, budget=240):
        """Số liệu chỉ có thêm mỗi ngày một lần và API giới hạn tốc độ, nên chỉ tải bài còn thiếu ngày.

        `through` là ngày cuối đã có số liệu của từng bài: ngày sau đó là "chưa biết", không phải 0.
        """
        store = load("wikipedia.json", {})
        yesterday = str(self.today - timedelta(days=1))
        names = [n for t in self.cfg["topics"] for n in t["wiki"]]
        store = {n: v for n, v in store.items() if n in names}
        due = sorted((n for n in names if store.get(n, {}).get("through", "") < yesterday),
                     key=lambda n: store.get(n, {}).get("through", ""))
        start, deadline = self.today - timedelta(days=self.cfg["keep_days"]), time.monotonic() + budget
        fetched, missing, errors = [], [], []
        for name in due:
            if time.monotonic() > deadline:
                break
            try:
                views = sources.wikipedia(name, start, self.today)
            except Exception as e:
                errors.append(error_text(e))
                continue
            if views is None:
                missing.append(name)
            else:
                store[name] = {"views": views}
                fetched.append(name)
        latest = max((max(store[n]["views"]) for n in fetched if store[n]["views"]), default="")
        for n in fetched:
            store[n]["through"] = latest
        save("wikipedia.json", store)
        detail = f"{len(fetched)} bài được tải, đang có {len(store)}/{len(names)} bài"
        if missing:
            detail += "; không có dữ liệu: " + ", ".join(missing)
        if errors:
            detail += f"; {len(errors)} lỗi ({errors[-1]})"
        self.record("wikipedia", bool(fetched) or not due, detail)

    def suggest(self):
        store = load("suggestions.json", {})
        ok, err = 0, ""
        for tid, seeds in self.cfg["suggest_seeds"].items():
            for s in seeds:
                try:
                    store.setdefault(tid, {})[s] = sources.google_suggest(s)
                    ok += 1
                except Exception as e:
                    err = error_text(e)
                time.sleep(0.2)
        save("suggestions.json", store)
        self.record("google_suggest", ok > 0, f"{ok} từ gốc" if ok else err)

    def add_videos(self, videos):
        """Gộp vào kho video chung; chỉ giữ video có từ khoá trong tiêu đề, luôn lấy lượt xem mới nhất."""
        n = 0
        for v in videos:
            if is_vietnamese(v["title"]) and self.cls.match(v["title"])[0]:
                self.videos[v["id"]] = v
                n += 1
        return n

    def youtube_channels(self):
        key = os.environ.get("YOUTUBE_API_KEY", "").strip()
        ok = found = 0
        failed = []
        for name, cid in self.cfg["youtube_channels"].items():
            try:
                try:
                    videos = sources.youtube_channel(cid)
                except Exception:
                    if not key:
                        raise
                    videos = sources.youtube_channel_api(cid, key)
                found += self.add_videos(videos)
                ok += 1
            except Exception as e:
                failed.append(f"{name} ({error_text(e)})")
        detail = f"{ok} kênh, {found} video về giáo dục"
        self.record("youtube_channels", ok > 0, detail + ("; lỗi: " + ", ".join(failed) if failed else ""))

    def youtube_search(self):
        key = os.environ.get("YOUTUBE_API_KEY", "").strip()
        if not key:
            return self.record("youtube", False, "Chưa có khóa YOUTUBE_API_KEY", "needs_key")
        last = self.status.get("youtube", {}).get("last_success")
        # Google giới hạn số lượt tìm mỗi ngày: chỉ tìm lại sau 6 giờ.
        if last and self.now - datetime.fromisoformat(last) < timedelta(hours=5, minutes=30):
            return
        ok, found, err = 0, 0, ""
        for t in self.cfg["topics"]:
            try:
                found += self.add_videos(sources.youtube_search(t, key))
                ok += 1
            except Exception as e:
                err = error_text(e)
        self.record("youtube", ok > 0, f"{ok} chủ đề, {found} video" + (f", lỗi {err}" if err else ""))

    def app_store(self):
        try:
            apps = sources.app_store()
        except Exception as e:
            return self.record("app_store", False, error_text(e))
        store = load("apps.json", {"ranks": {}})
        store["current"] = apps
        store["ranks"][str(self.today)] = {a["id"]: a["rank"] for a in apps}
        cutoff = str(self.today - timedelta(days=self.cfg["keep_days"]))
        store["ranks"] = {d: r for d, r in store["ranks"].items() if d >= cutoff}
        save("apps.json", store)
        self.record("app_store", bool(apps), f"{len(apps)} ứng dụng")

    def build_apps(self):
        """Hạng hiện tại, kèm hạng 7 ngày trước nếu đã theo dõi đủ lâu."""
        store = load("apps.json", {"ranks": {}, "current": []})
        old = store["ranks"].get(str(self.today - timedelta(days=7)))
        return [{**a, "rank_7d": old.get(a["id"]) if old else None, "new": bool(old) and a["id"] not in old}
                for a in store["current"]]

    def finish(self):
        cutoff = str(self.today - timedelta(days=self.cfg["keep_days"]))
        self.articles = {k: a for k, a in self.articles.items() if a["at"][:10] >= cutoff}
        # Link Google News rất dài; chỉ giữ cho tin còn có thể hiện trong danh sách.
        recent = str(self.today - timedelta(days=14))
        for a in self.articles.values():
            if a["at"][:10] < recent:
                a.pop("url", None)
        save_articles(self.articles)
        old = str(self.today - timedelta(days=60))
        self.videos = {k: v for k, v in self.videos.items() if v["at"][:10] >= old}
        save("videos.json", self.videos)
        save("status.json", self.status)
        OUT.write_text(json.dumps(self.build(), ensure_ascii=False, separators=(",", ":")), "utf-8")

    def build(self):
        """Gộp thành chuỗi theo ngày. Ngày cuối là hôm qua: hôm nay chưa trọn nên không đem so sánh."""
        windows = load("news_windows.json", {})
        days = [str(self.today - timedelta(days=i)) for i in range(90, 0, -1)]
        pos = {d: i for i, d in enumerate(days)}
        zero = lambda: [0] * len(days)
        topic_news, kw_news, total = defaultdict(zero), defaultdict(zero), zero()
        kw_topic = {k: t["id"] for t in self.cfg["topics"] for k in t["keywords"]}
        publishers = defaultdict(Counter)
        listed = []
        for a in sorted(self.articles.values(), key=lambda a: a["at"], reverse=True):
            topics, kws = self.cls.match(a["title"])
            if not topics:
                continue
            i = pos.get(a["at"][:10])
            if i is not None:
                total[i] += 1
                publishers[a["source"]][i] += 1
                for t in topics:
                    topic_news[t][i] += 1
                for k in kws:
                    kw_news[k][i] += 1
            if len(listed) < 400 and "url" in a:
                listed.append({**a, "topics": topics})
        # Theo từng chủ đề, để bộ lọc chủ đề áp dụng được cho bảng nguồn báo.
        pub_topic = defaultdict(lambda: defaultdict(Counter))
        for a in self.articles.values():
            i = pos.get(a["at"][:10])
            if i is not None:
                for t in self.cls.match(a["title"])[0]:
                    pub_topic[t][a["source"]][i] += 1
        sparse = lambda table: {s: sorted(c.items()) for s, c in
                                sorted(table.items(), key=lambda x: -x[1].total())[:40]}
        wiki, trends = load("wikipedia.json", {}), load("trends.json", {"current": [], "education": {}})
        videos = defaultdict(list)
        for v in self.videos.values():
            for t in self.cls.match(v["title"])[0]:
                videos[t].append({"title": v["title"], "channel": v["channel"], "at": v["at"], "views": v["views"],
                                  "url": "https://www.youtube.com/watch?v=" + v["id"]})
        topics = []
        for t in self.cfg["topics"]:
            arts = {n: [wiki[n]["views"].get(d, 0) if d <= wiki[n]["through"] else None for d in days]
                    for n in t["wiki"] if n in wiki}
            topics.append({"id": t["id"], "name": t["name"], "news": topic_news[t["id"]], "wiki": arts,
                           "publishers": sparse(pub_topic[t["id"]]),
                           "suggestions": load("suggestions.json", {}).get(t["id"], {}),
                           "videos": sorted(videos[t["id"]], key=lambda v: -v["views"])[:60]})
        return {"generated_at": self.now.isoformat(timespec="seconds"), "days": days,
                "news_from": windows.get("first"), "news_total": total, "topics": topics,
                "keywords": [{"term": k, "topic": kw_topic[k], "news": v} for k, v in kw_news.items()],
                "publishers": sparse(publishers), "articles": listed, "apps": self.build_apps(),
                "trends": {"current": trends["current"], "hcm": trends.get("hcm", []),
                           "education": sorted(trends["education"].values(), key=lambda x: x["last_seen"], reverse=True)},
                "status": self.status}


def main():
    STATE.mkdir(exist_ok=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    run = Run(json.loads((Path(__file__).parent / "config.json").read_text("utf-8")), datetime.now(VN))
    with ThreadPoolExecutor(1) as background:
        wiki = background.submit(run.wikipedia)
        for step in (run.trends, run.press, run.google_news, run.suggest, run.app_store,
                     run.youtube_channels, run.youtube_search):
            step()
        wiki.result()
    if not any(s["ok"] for s in run.status.values()):
        print("Mọi nguồn đều lỗi: giữ nguyên dữ liệu cũ.", file=sys.stderr)
        return 1
    run.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
