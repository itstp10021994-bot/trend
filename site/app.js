"use strict";
const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const nf = new Intl.NumberFormat("vi-VN");
const compact = (n) => n >= 1e6 ? nf.format(+(n / 1e6).toFixed(1)) + " Tr" : nf.format(n);
const sum = (a) => a.reduce((x, y) => x + (y || 0), 0);
const dm = (d) => `${+d.slice(8, 10)}/${+d.slice(5, 7)}`;
const state = { range: 30, topic: "all", shown: 12, q: "" };
let D = null;

/* Mọi chữ từ dữ liệu đi qua textContent, không ghép vào HTML. */
function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k in e ? (e[k] = v) : e.setAttribute(k, v);
  e.append(...kids.filter((k) => k != null));
  return e;
}
function svg(tag, attrs, ...kids) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...kids);
  return e;
}
const safe = (u) => /^https?:\/\//.test(u || "") ? u : null;
const link = (text, url) => safe(url) ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer", textContent: text }) : el("span", { textContent: text });
const empty = (t) => el("p", { className: "empty", textContent: t });
const nameOf = (id) => D.topics.find((t) => t.id === id)?.name || "";

/* Bỏ các ngày cuối chưa công bố (null), rồi so N ngày gần nhất với N ngày trước đó. */
function windowed(series, from) {
  let end = series.length;
  while (end && series[end - 1] == null) end--;
  const n = state.range, start = Math.max(0, end - n), prevStart = start - n;
  const has = prevStart >= 0 && (!from || D.days[prevStart] >= from);
  const now = sum(series.slice(start, end)), prev = has ? sum(series.slice(prevStart, start)) : null;
  return { now, prev, pct: prev >= 10 ? (now - prev) / prev * 100 : null, start, end, values: series.slice(start, end), days: D.days.slice(start, end) };
}
function delta(w) {
  if (w.pct == null) return el("span", { className: "delta muted", textContent: w.prev == null ? "Chưa đủ lịch sử" : "Kỳ trước quá ít" });
  const r = Math.round(w.pct);
  return el("span", { className: "delta " + (r > 0 ? "up" : r < 0 ? "down" : "muted"), textContent: r ? `${r > 0 ? "▲ +" : "▼ −"}${nf.format(Math.abs(r))}%` : "Không đổi" });
}
const wikiSeries = (topics) => D.days.map((_, i) => {
  const v = topics.flatMap((t) => Object.values(t.wiki).map((a) => a[i]));
  return v.length && v.every((x) => x != null) ? sum(v) : null; // thiếu một bài thì chưa cộng được
});
const picked = () => state.topic === "all" ? D.topics : D.topics.filter((t) => t.id === state.topic);
const newsSeries = () => state.topic === "all" ? D.news_total : picked()[0].news;

/* Video đăng trong khoảng đang chọn (tính cả hôm nay); một video thuộc nhiều chủ đề chỉ tính một lần. */
function videosOf(topics) {
  const first = D.days[D.days.length - state.range], seen = new Set();
  return topics.flatMap((t) => t.videos).filter((v) => v.at.slice(0, 10) >= first && !seen.has(v.url) && seen.add(v.url)).sort((a, b) => b.views - a.views);
}
function showTip(x, y, value, label) {
  const t = $("tip");
  t.replaceChildren(el("b", { textContent: value }), label);
  t.hidden = false;
  const r = t.getBoundingClientRect();
  t.style.left = Math.max(6, Math.min(innerWidth - r.width - 6, x - r.width / 2)) + "px";
  t.style.top = Math.max(6, y - r.height - 14) + "px";
}
const hideTip = () => { $("tip").hidden = true; };

function ticks(max) {
  const raw = Math.max(max, 1) / 4, p = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 2.5, 5, 10].find((m) => m * p >= raw) * p), out = [];
  for (let v = 0; v < max + step; v += step) out.push(v);
  return out;
}

function lineChart(box, title, sub, w, unit, color) {
  box.replaceChildren(el("h2", { textContent: title }), el("p", { className: "sub", textContent: sub }));
  if (!w.now) return box.append(empty("Chưa có dữ liệu cho lựa chọn này."));
  const holder = el("div", { className: "chart", tabIndex: 0, role: "img" });
  holder.setAttribute("aria-label", `${title}: tổng ${nf.format(w.now)} ${unit} trong ${w.days.length} ngày. Dùng phím trái, phải để xem từng ngày.`);
  box.append(holder);
  const W = Math.max(260, holder.clientWidth), H = 230, L = 46, R = 14, T = 12, B = 26, n = w.values.length;
  const tk = ticks(Math.max(...w.values)), top = tk.at(-1);
  const x = (i) => L + (n > 1 ? i / (n - 1) : .5) * (W - L - R), y = (v) => H - B - v / top * (H - T - B);
  const g = svg("svg", { viewBox: `0 0 ${W} ${H}`, height: H, "aria-hidden": "true" });
  for (const v of tk) {
    g.append(svg("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: v ? "var(--line)" : "var(--axis)" }),
      svg("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, top >= 1e4 && v ? compact(v) : nf.format(v)));
  }
  const every = Math.ceil(n / Math.max(3, Math.floor((W - L) / 75)));
  for (let i = n - 1; i >= 0; i -= every) g.append(svg("text", { x: x(i), y: H - 6, "text-anchor": i === n - 1 ? "end" : "middle" }, dm(w.days[i])));
  const pts = w.values.map((v, i) => `${x(i)},${y(v || 0)}`).join("L");
  g.append(svg("path", { d: `M${pts}L${x(n - 1)},${y(0)}L${x(0)},${y(0)}Z`, fill: color, opacity: .1 }),
    svg("path", { d: "M" + pts, fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  const hair = svg("line", { y1: T, y2: H - B, stroke: "var(--axis)", visibility: "hidden" });
  const dot = svg("circle", { r: 5, fill: color, stroke: "var(--card)", "stroke-width": 2 });
  const place = (i) => { dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(w.values[i] || 0)); };
  let cur = n - 1;
  place(cur);
  g.append(hair, dot);
  holder.append(g);
  const point = (i) => {
    cur = Math.max(0, Math.min(n - 1, i));
    place(cur);
    hair.setAttribute("x1", x(cur)); hair.setAttribute("x2", x(cur)); hair.setAttribute("visibility", "visible");
    const r = holder.getBoundingClientRect();
    showTip(r.left + x(cur) * r.width / W, r.top + y(w.values[cur] || 0), `${nf.format(w.values[cur] || 0)} ${unit}`, dm(w.days[cur]));
  };
  const leave = () => { hideTip(); hair.setAttribute("visibility", "hidden"); cur = n - 1; place(cur); };
  holder.onpointermove = (e) => { const r = holder.getBoundingClientRect(); point(Math.round(((e.clientX - r.left) * W / r.width - L) / (W - L - R) * (n - 1))); };
  holder.onpointerleave = holder.onblur = leave;
  holder.onfocus = () => { if (holder.matches(":focus-visible")) point(cur); };
  holder.onkeydown = (e) => { const s = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (s) { e.preventDefault(); point(cur + s); } };
  box.append(el("details", {}, el("summary", { textContent: "Xem dạng bảng" }), el("div", { className: "scroll" },
    table(["Ngày", unit], w.days.map((d, i) => [dm(d), nf.format(w.values[i] || 0)]).reverse(), [1]))));
}
function table(head, rows, nums = []) {
  const cell = (tag, c, i) => el(tag, { className: nums.includes(i) ? "num" : "" }, c);
  return el("table", {}, el("thead", {}, el("tr", {}, ...head.map((h, i) => cell("th", h, i)))),
    el("tbody", {}, ...rows.map((r) => el("tr", {}, ...r.map((c, i) => cell("td", c, i))))));
}
function spark(values, label) {
  const m = Math.max(...values, 1), n = values.length;
  const s = svg("svg", { viewBox: "0 0 100 26", height: 26, preserveAspectRatio: "none", role: "img", "aria-label": label });
  s.style.width = "100px";
  s.append(svg("path", { d: "M" + values.map((v, i) => `${i / (n - 1) * 100},${24 - v / m * 22}`).join("L"), fill: "none", stroke: "var(--news)", "stroke-width": 1.5, "vector-effect": "non-scaling-stroke" }));
  return s;
}
const bar = (v, max, cls = "") => { const b = el("div", { className: "bar " + cls }); b.style.width = v ? v / max * 100 + "%" : "0"; if (!v) b.style.minWidth = "0"; return b; };

function render() {
  const from = D.news_from, sel = picked();
  const stats = D.topics.map((t) => ({ t, n: windowed(t.news, from), v: sum(videosOf([t]).map((v) => v.views)) }));
  const byNews = [...stats].sort((a, b) => b.n.now - a.n.now);
  const rising = stats.filter((s) => s.n.pct > 0 && s.n.now >= 10).sort((a, b) => b.n.pct - a.n.pct)[0];
  const lede = $("lede");
  if (!byNews[0].n.now) lede.textContent = "Chưa thu thập được tin giáo dục trong khoảng này.";
  else lede.textContent = `${state.range} ngày qua, báo chí viết nhiều nhất về ${byNews[0].t.name.toLowerCase().replace("ai &", "AI &")}` +
    (rising ? `. ${rising.t.name} tăng nhanh nhất, thêm ${nf.format(Math.round(rising.n.pct))}% số bài.` : ".");

  const n = windowed(newsSeries(), from), w = windowed(wikiSeries(sel));
  const vids = videosOf(sel);
  const kws = D.keywords.filter((k) => state.topic === "all" || k.topic === state.topic)
    .map((k) => ({ ...k, w: windowed(k.news, from) })).filter((k) => k.w.now).sort((a, b) => b.w.now - a.w.now);
  const edu = D.trends.current.filter((t) => t.education).length;
  const kpi = (label, value, foot, txt) => el("div", { className: "kpi" }, el("span", { className: "muted", textContent: label }), el("b", { className: txt ? "txt" : "", textContent: value }), foot);
  const note = (t) => el("span", { className: "delta muted", textContent: t });
  $("kpis").replaceChildren(
    kpi("Bài báo", nf.format(n.now), delta(n)), kpi("Lượt xem video YouTube", compact(sum(vids.map((v) => v.views))), note(`${nf.format(vids.length)} video`)),
    kpi("Từ khóa nổi bật", kws[0]?.term || "Chưa có", note(kws[0] ? `${nf.format(kws[0].w.now)} bài` : ""), true),
    kpi("Giáo dục trong top tìm kiếm", D.trends.current.length ? `${edu}/${D.trends.current.length}` : "Chưa có", note("Google Trends, hiện tại")));

  const scope = state.topic === "all" ? "Tất cả chủ đề" : nameOf(state.topic);
  lineChart($("newsChart"), "Báo chí đưa tin mỗi ngày", `${scope}, số bài`, n, "bài", "var(--news)");
  lineChart($("wikiChart"), "Lượt tra cứu Wikipedia mỗi ngày", `${scope}, lượt xem các bài liên quan`, w, "lượt xem", "var(--wiki)");

  const mn = Math.max(...stats.map((s) => s.n.now), 1), mv = Math.max(...stats.map((s) => s.v), 1);
  const tt = table(["Chủ đề", "Bài báo", "", "Thay đổi", "Lượt xem YouTube", ""], byNews.map((s) => [
    el("button", { type: "button", className: "link", textContent: s.t.name, onclick: () => setTopic(state.topic === s.t.id ? "all" : s.t.id) }),
    bar(s.n.now, mn), nf.format(s.n.now), delta(s.n), bar(s.v, mv, "w"), compact(s.v)]), [2, 5]);
  $("topics").replaceChildren(...tt.childNodes);
  $("topics").querySelectorAll("tbody tr").forEach((r, i) => {
    r.setAttribute("aria-current", byNews[i].t.id === state.topic);
    r.children[1].className = r.children[4].className = "barcell";
  });

  $("keywords").replaceChildren(...(kws.length ? table(["Từ khóa", "Chủ đề", "Diễn biến", "Số bài", "Thay đổi"], kws.slice(0, 12).map((k) => [
    el("strong", { textContent: k.term }), nameOf(k.topic), spark(k.w.values, `Số bài mỗi ngày của ${k.term}`), nf.format(k.w.now), delta(k.w)]), [3]).childNodes
    : [el("caption", { className: "empty", textContent: "Chưa có từ khóa nào trong khoảng này." })]));
  $("keywords").querySelectorAll("tr").forEach((r) => { r.children[1]?.classList.add("opt"); r.children[2]?.classList.add("opt"); });

  const trendItem = (t, when) => el("div", { className: "item" }, el("div", {}, link(t.term, "https://trends.google.com/trends/explore?geo=VN&q=" + encodeURIComponent(t.term)),
    el("div", { className: "meta" }, when || "", t.news[0] ? link(t.news[0].title, t.news[0].url) : "")), el("strong", { className: "num", textContent: t.traffic ? nf.format(t.traffic) + "+" : "" }));
  $("trends").replaceChildren(el("h3", { textContent: "Liên quan giáo dục, 30 ngày qua" }),
    ...(D.trends.education.length ? D.trends.education.slice(0, 6).map((t) => trendItem(t, `${dm(t.last_seen)} · ${(t.places || ["Cả nước"]).join(", ")} · `)) : [empty("Chưa có từ khóa giáo dục nào lọt top kể từ khi bắt đầu theo dõi.")]),
    el("h3", { textContent: "TP.HCM, mọi lĩnh vực, hiện tại", style: "margin-top:18px" }),
    ...(D.trends.hcm?.length ? [...D.trends.hcm].sort((a, b) => b.traffic - a.traffic).slice(0, 5).map((t) => trendItem(t)) : [empty("Chưa tải được danh sách TP.HCM.")]),
    el("h3", { textContent: "Cả nước, mọi lĩnh vực, hiện tại", style: "margin-top:18px" }),
    ...(D.trends.current.length ? D.trends.current.slice(0, 5).map((t) => trendItem(t)) : [empty("Chưa tải được Google Trends.")]));

  const all = state.topic === "all"; // xem tất cả: mỗi chủ đề một nhóm ngắn
  const sug = sel.flatMap((t) => Object.entries(t.suggestions).filter(([, v]) => v.length).slice(0, all ? 1 : 9));
  $("suggest").replaceChildren(...(sug.length ? sug.flatMap(([seed, list]) => [el("h3", { textContent: seed }),
    el("div", { className: "chips" }, ...list.slice(0, all ? 4 : 10).map((s) => link(s, "https://www.google.com/search?q=" + encodeURIComponent(s))))]) : [empty("Chưa có gợi ý tìm kiếm.")]));

  const pubs = Object.entries(state.topic === "all" ? D.publishers : sel[0].publishers)
    .map(([name, c]) => [name, sum(c.filter(([i]) => i >= n.start && i < n.end).map(([, v]) => v))]).filter((p) => p[1]).sort((a, b) => b[1] - a[1]).slice(0, 12);
  $("publishers").replaceChildren(...(pubs.length ? pubs.map(([name, v]) => el("div", { className: "pub" }, el("span", { textContent: name }), bar(v, pubs[0][1]), el("span", { className: "num", textContent: nf.format(v) }))) : [empty("Chưa có dữ liệu.")]));

  $("videos").replaceChildren(...(vids.length ? vids.slice(0, 5).map((v) => el("div", { className: "item" }, el("div", {}, link(v.title, v.url), el("div", { className: "meta", textContent: `${v.channel} · ${dm(v.at)}` })), el("strong", { className: "num", textContent: compact(v.views) }))) : [empty("Chưa có video nào về chủ đề này trong khoảng đã chọn.")]));
  const move = (a) => a.new ? "Mới" : a.rank_7d == null || a.rank_7d === a.rank ? "" : a.rank_7d > a.rank ? `▲ ${a.rank_7d - a.rank}` : `▼ ${a.rank - a.rank_7d}`;
  $("apps").replaceChildren(...(D.apps.length ? D.apps.slice(0, 10).map((a) => el("div", { className: "item" }, el("div", {}, link(`${a.rank}. ${a.name}`, a.url), el("div", { className: "meta", textContent: a.developer })), el("span", { className: "delta muted", title: "So với 7 ngày trước", textContent: move(a) }))) : [empty("Chưa tải được bảng xếp hạng.")]));
  renderArticles();
}
function renderArticles() {
  const q = state.q.normalize("NFC").toLowerCase();
  const list = D.articles.filter((a) => (state.topic === "all" || a.topics.includes(state.topic)) && a.title.normalize("NFC").toLowerCase().includes(q));
  $("articles").replaceChildren(...(list.length ? list.slice(0, state.shown).map((a) => el("div", { className: "item" }, el("div", {}, link(a.title, a.url),
    el("div", { className: "meta", textContent: `${a.source} · ${a.topics.map(nameOf).join(", ")}` })), el("span", { className: "meta num", textContent: `${a.at.slice(11, 16)} ${dm(a.at)}` }))) : [empty("Không có bài viết phù hợp.")]));
  $("more").hidden = list.length <= state.shown;
}
function renderSources() {
  const names = { google_trends: "Google Trends (RSS)", google_news: "Google News (RSS)", wikipedia: "Wikipedia tiếng Việt (Wikimedia API)", google_suggest: "Gợi ý tìm kiếm Google", youtube_channels: "Kênh YouTube (feed công khai)", youtube: "Tìm kiếm YouTube (Data API)", app_store: "App Store Việt Nam" };
  const labels = { ok: "✓ Hoạt động", error: "✕ Lỗi", needs_key: "○ Chưa bật" };
  $("sources").replaceChildren(...table(["Nguồn", "Trạng thái", "Lần tải gần nhất", "Lần thành công gần nhất"], Object.entries(D.status).map(([id, s]) => [
    names[id] || id.replace("press:", "") + " (RSS)", labels[s.state], s.detail, s.last_success ? `${s.last_success.slice(11, 16)} ${dm(s.last_success)}` : "Chưa có"])).childNodes);
}
function renderAge() {
  const h = (Date.now() - new Date(D.generated_at)) / 36e5;
  const ago = h < 1 ? `${Math.max(1, Math.round(h * 60))} phút trước` : h < 48 ? `${Math.round(h)} giờ trước` : `${Math.round(h / 24)} ngày trước`;
  $("updated").textContent = `Cập nhật ${ago}` + (h > 12 ? ". Dữ liệu đang cũ hơn bình thường, hãy kiểm tra tab Actions trên GitHub." : ". Tự động làm mới mỗi 3 giờ.");
}
function setTopic(id) { state.topic = id; state.shown = 12; $("topic").value = id; hideTip(); render(); }

async function refresh() {
  try {
    const r = await fetch("data/dashboard.json", { cache: "no-cache" });
    if (!r.ok) throw new Error(r.status);
    const next = await r.json(), changed = next.generated_at !== D?.generated_at, first = !D;
    D = next;
    if (first) {
      $("topic").append(el("option", { value: "all", textContent: "Tất cả chủ đề" }), ...D.topics.map((t) => el("option", { value: t.id, textContent: t.name })));
      $("app").hidden = false;
    }
    if (changed) { render(); renderSources(); }
    renderAge();
  } catch (e) {
    if (D) renderAge();
    else $("updated").textContent = "Không tải được dữ liệu. Hãy tải lại trang, hoặc chạy bộ thu thập nếu đây là lần đầu.";
  }
}
for (const d of [7, 14, 30]) $("ranges").append(el("label", {}, el("input", { type: "radio", name: "range", value: d, checked: d === state.range, onchange: () => { state.range = d; render(); } }), `${d} ngày`));
$("topic").onchange = (e) => setTopic(e.target.value);
$("search").oninput = (e) => { state.q = e.target.value; state.shown = 12; renderArticles(); };
$("more").onclick = () => { state.shown += 20; renderArticles(); };
$("theme").onclick = () => {
  const root = document.documentElement, dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme:dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("theme", root.dataset.theme); } catch {}
};
let timer, lastW = innerWidth;
addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(() => { if (D && innerWidth !== lastW) { lastW = innerWidth; render(); } }, 150); });
addEventListener("scroll", hideTip, { passive: true });
refresh();
setInterval(refresh, 10 * 60 * 1000);
