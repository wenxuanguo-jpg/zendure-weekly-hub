#!/usr/bin/env python3
"""Rebuild price/index.html (逐 SKU 价格一页, 2026-12-24 新版式) from the public price monitor API.

Data sources (public, no login):
  https://plug-in-energy-price-monitor.pages.dev/api/snapshot
  https://plug-in-energy-price-monitor.pages.dev/api/price-history?since=YYYY-MM-DD          (Germany)
  https://plug-in-energy-price-monitor.pages.dev/api/price-history?market=nl&since=YYYY-MM-DD (Netherlands)

New layout (confirmed 2026-12-24): a 「给 Zendure 的建议」 block on top, then one table.
Each market (德国, 荷兰) has six columns, in this order:
  基准价（官网）、今日比价价、差额 €、差额 %、官网走势 · 周增减、比价走势 · 周增减
The official trend is the grey dashed line (svg data-kind="off"); the comparison trend is
the solid line (svg data-kind="cmp"). Zendure rows are <tr class="sku z">, other brands
<tr class="sku">; both are updated.

The existing price/index.html is used as the template (layout, product images, names and
styles are kept). Only the SKU rows, header dates, title, subtitle, meta dates and the
footer notes are rewritten. Rules follow the 2026-12-24 page:
  - Window = data day minus 7 days .. data day (8 days), same for both markets and both
    kinds of trend. Missing days stay missing (no forward fill); gaps break the line.
  - 基准价 = official price only if it was verified and captured on the data day and the
    monitor reports no official-price error; otherwise 「未公开」 (no public price) or
    「未取到」. Comparison prices and retained old quotes are never substituted.
  - 今日比价价: Netherlands shows the date (<em class="st">MM-DD</em>) when the last
    comparison price is older than the data day.
  - 周增减 = change from the window start to the last day with data in the window; 「—」
    when the start has no data or fewer than two days have data; 「至MM-DD」 when the last
    day with data is before the window end.
  - Trend cell: 「仅 N 天」 when some days are missing (「仅 MM-DD」 for a single day);
    official trend with no data at all: <span class="noff">未取到</span>.

「给 Zendure 的建议」 is written by hand and cannot be regenerated reliably. The block
carries data-recs-date="YYYY-MM-DD" (added on the first run, equal to the template's data
date). If the new data date differs, the price table is still updated, and a visible note
is added under the heading saying the advice is based on the earlier date. The advice text
itself is left unchanged and is never rewritten by this script. When the advice is later
rewritten for a new date, set data-recs-date to that date; the note is removed on the next
run whose data date matches.

Usage:
  python3 scripts/build_price_page.py                 # fetch live data, write price/index.html
  python3 scripts/build_price_page.py --data-dir DIR  # use snapshot.json, price_history_de.json,
                                                    # price_history_nl.json from DIR (offline test)
  python3 scripts/build_price_page.py --template FILE --out FILE
Exits non-zero without writing if the template is not the new layout (e.g. the broken
2026-12-25 page), if the advice block belongs to another date, if the data looks stale,
or if the generated page fails the structure check.
"""
import argparse, json, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone

BASE = "https://plug-in-energy-price-monitor.pages.dev"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "price", "index.html")
SH = timezone(timedelta(hours=8))

BRAND_CN = {"anker": "安克", "ecoflow": "EcoFlow", "marstek": "Marstek", "zendure": "Zendure"}
# Short names used in the footer notes (same wording as the 2026-12-24 page).
SHORT = {
    "ecoflow-battery": "EcoFlow 扩展电池", "ecoflow-stream": "EcoFlow Stream 5000",
    "ecoflow-stream-ac": "EcoFlow STREAM AC 5000",
    "anker-bp2700": "安克 BP2700", "anker-bp5000": "安克 BP5000", "anker-bp7000": "安克 BP7000",
    "anker-e1600": "安克 E1600", "anker-e1600-pro": "安克 E1600 Pro", "anker-e2700": "安克 E2700 Pro",
    "anker-e5000": "安克 E5000 Pro", "anker-max-ac": "安克 Solarbank Max AC",
    "marstek-mini": "Marstek Venus E Mini", "marstek-venus": "Marstek Venus E 3.0",
    "zendure-2400-ac": "Zendure 2400 AC Plus", "zendure-2400-pro": "Zendure 2400 Pro",
    "zendure-3000-mix-ac": "Zendure 3000 Mix AC+", "zendure-4000-mix-ac": "Zendure 4000 Mix AC+",
    "zendure-4000-mix-pro": "Zendure 4000 Mix Pro", "zendure-ab3000l": "Zendure AB3000L",
}

ROW_RE = re.compile(r'<tr class="sku(?: z)?">.*?</tr>', re.S)
TD_RE = re.compile(r'<td([^>]*)>(.*?)</td>', re.S)
SVG_RE = re.compile(r'<svg class="sp"[^>]*>.*?</svg>', re.S)


def fail(msg):
    sys.exit("build_price_page: " + msg + " (page not written)")


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "zendure-weekly-hub/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def sh_day(ts):
    if not ts:
        return None
    ts = ts.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return ts[:10]
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(SH).date().isoformat()


def sh_minute(ts):
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(SH).strftime("%Y-%m-%d %H:%M")


def md(d):
    return d[5:]


def fmt(v):
    return f"{abs(v):,.2f}"


def signed(v):
    if abs(v) < 0.005:
        return "0.00"
    return ("+" if v > 0 else "−") + fmt(v)


def pct(v):
    if abs(v) < 0.05:
        return "0.0%"
    return ("+" if v > 0 else "−") + f"{abs(v):.1f}%"


def cls_of(v):
    if abs(v) < 0.005:
        return "flat"
    return "down" if v < 0 else "up"


def day_range(a, b):
    d = a
    while d <= b:
        yield d.isoformat()
        d += timedelta(days=1)


def series_map(points):
    out = {}
    for p in points or []:
        d = p.get("day") or p.get("date")
        if d and p.get("price") is not None:
            out[d] = p["price"]
    return out


def spark(series, sku, market, kind):
    """Sparkline with gaps left open; same drawing as the 2026-12-24 page."""
    n = len(series)
    pts = [(i, v) for i, v in enumerate(series) if v is not None]
    if not pts:
        return ""
    vals = [v for _, v in pts]
    lo, hi = min(vals), max(vals)
    X = lambda i: 3 + 94 * i / (n - 1) if n > 1 else 50.0
    Y = lambda v: 11.0 if hi - lo < 1e-9 else 19 - 16 * (v - lo) / (hi - lo)
    fi, fv = pts[0]
    li, lv = pts[-1]
    col = "#6b7280" if abs(lv - fv) < 0.005 else ("#0f7b4f" if lv < fv else "#c2410c")
    parts = []
    if hi - lo >= 1e-9:
        parts.append(f'<line x1="3" x2="97" y1="{Y(fv):.1f}" y2="{Y(fv):.1f}" stroke="#d1d5db" stroke-width="0.8" stroke-dasharray="2 2"/>')
    segs, cur, prev = [], [], None
    for i, v in pts:
        if prev is not None and i != prev + 1:
            segs.append(cur)
            cur = []
        cur.append((i, v))
        prev = i
    segs.append(cur)
    dash = ' stroke-dasharray="3 2"' if kind == "off" else ""
    for sg in segs:
        if len(sg) >= 2:
            points = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in sg)
            parts.append(f'<polyline points="{points}" fill="none" stroke="{col}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"{dash}/>')
        elif len(segs) > 1 or len(pts) == 1:
            i, v = sg[0]
            if not (i == fi or i == li):
                parts.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="1.4" fill="{col}"/>')
    if len(pts) == 1:
        i, v = pts[0]
        parts.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="2.4" fill="{col}"/>')
    else:
        parts.append(f'<circle cx="{X(fi):.1f}" cy="{Y(fv):.1f}" r="2" fill="#fff" stroke="{col}" stroke-width="1.2"/>')
        parts.append(f'<circle cx="{X(li):.1f}" cy="{Y(lv):.1f}" r="2.4" fill="{col}"/>')
    ds = ",".join("" if v is None else f"{v:g}" for v in series)
    return (f'<svg class="sp" width="76" height="18" viewBox="0 0 100 22" data-sku="{sku}" data-market="{market}" '
            f'data-kind="{kind}" data-series="{ds}">' + "".join(parts) + "</svg>")


def week_html(series, window):
    pts = [(i, v) for i, v in enumerate(series) if v is not None]
    if series[0] is None or len(pts) < 2:
        return '<span class="wk na"><b>—</b></span>'
    li, lv = pts[-1]
    d = lv - series[0]
    title = f"{md(window[0])} {fmt(series[0])} → {md(window[li])} {fmt(lv)}"
    extra = f"<u>至{md(window[li])}</u>" if li != len(window) - 1 else ""
    return f'<span class="wk {cls_of(d)}" title="{title}"><b>{signed(d)}</b><i>{pct(d / series[0] * 100)}</i>{extra}</span>'


def trend_cell(series, sku, market, kind, window):
    pts = [(i, v) for i, v in enumerate(series) if v is not None]
    if not pts:
        if kind == "off":
            return '<td class="spc"><span class="noff">未取到</span></td>'
        return '<td class="spc"><span class="wk na"><b>—</b></span></td>'
    note = ""
    if len(pts) < len(window):
        note = (f'<em class="pn">仅 {md(window[pts[0][0]])}</em>' if len(pts) == 1
                else f'<em class="pn">仅 {len(pts)} 天</em>')
    return f'<td class="spc">{spark(series, sku, market, kind)}{week_html(series, window)}{note}</td>'


def official(p, market, data_day):
    """Return (price or None, status, capture day or None, error or None)."""
    if market == "de":
        o = p.get("officialPrice") or {}
        err = p.get("officialLastError")
    else:
        nl = (p.get("markets") or {}).get("nl") or {}
        o = nl.get("officialPrice") or {}
        err = nl.get("officialLastError")
    st = o.get("status")
    cap = sh_day(o.get("capturedAt"))
    if st == "no-public-price":
        return None, "no-public-price", cap, err
    if st == "verified" and o.get("price") is not None:
        if cap == data_day and not err:
            return o["price"], "ok", cap, None
        return None, "stale", cap, err
    return None, "missing", cap, err


# ---------------------------------------------------------------- template checks

def svg_info(inner):
    m = SVG_RE.search(inner)
    if not m:
        return None
    s = m.group(0)
    g = lambda k: (re.search(rf'{k}="([^"]*)"', s) or [None, None])[1]
    return g("data-sku"), g("data-market"), g("data-kind")


def check_layout(doc, label):
    """Return a list of problems if doc is not the confirmed new layout."""
    errs = []
    head = re.search(r"<thead>.*?</thead>", doc, re.S)
    if not head:
        return [f"{label}: no table header"]
    ths = [re.sub(r"<[^>]+>", " ", t).strip() for t in re.findall(r"<th[^>]*>(.*?)</th>", head.group(0), re.S)]
    want = ["基准价", "今日比价价", "差额 €", "差额 %", "官网走势 · 周增减", "比价走势 · 周增减"] * 2
    cols = [t for t in ths if any(t.startswith(w) for w in ("基准价", "今日比价价", "差额", "官网走势", "比价走势"))]
    if len(cols) != 12 or any(not c.startswith(w) for c, w in zip(cols, want)):
        errs.append(f"{label}: header columns are not 基准价、今日比价价、差额 €、差额 %、官网走势、比价走势 for both markets")
    rows = ROW_RE.findall(doc)
    if not rows:
        errs.append(f"{label}: no SKU rows")
    for row in rows:
        tds = TD_RE.findall(row)
        name = re.sub(r"<[^>]+>", "", tds[1][1]) if len(tds) > 1 else "?"
        cells = tds[2:]
        blocks = []
        if cells and "none" in cells[-1][0] and 'colspan="6"' in cells[-1][0]:
            blocks = [("de", cells[:6])]
            if len(cells) != 7:
                errs.append(f"{label}: {name}: expected 6 German cells + 荷兰无此 SKU")
        else:
            blocks = [("de", cells[:6]), ("nl", cells[6:])]
            if len(cells) != 12:
                errs.append(f"{label}: {name}: expected 12 market cells, found {len(cells)}")
        for market, b in blocks:
            if len(b) != 6:
                continue
            a = [x[0] for x in b]
            if not (("base" in a[0]) or ("miss" in a[0])):
                errs.append(f"{label}: {name} {market}: first cell is not 基准价")
            if "today" not in a[1] and "miss" not in a[1]:
                errs.append(f"{label}: {name} {market}: second cell is not 今日比价价 (columns shifted?)")
            if "base" in a[1] or "miss" in a[1] and "today" in a[0]:
                errs.append(f"{label}: {name} {market}: 基准价 repeated")
            if 'class="c"' not in a[2] or 'class="c"' not in a[3]:
                errs.append(f"{label}: {name} {market}: 差额 cells misplaced")
            oi, ci = svg_info(b[4][1]), svg_info(b[5][1])
            if oi is None:
                if "noff" not in b[4][1]:
                    errs.append(f"{label}: {name} {market}: 官网走势 cell missing")
            elif oi[2] != "off" or oi[1] != market:
                errs.append(f"{label}: {name} {market}: 官网走势 cell is not data-kind=\"off\"")
            if ci is None or ci[2] != "cmp" or ci[1] != market:
                errs.append(f"{label}: {name} {market}: 比价走势 cell is not data-kind=\"cmp\"")
    return errs


def template_date(doc):
    m = re.search(r"<title>[^<]*· (\d{4}-\d\d-\d\d)</title>", doc)
    if not m:
        fail("template title has no data date")
    return m.group(1)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir")
    ap.add_argument("--template", default=PAGE)
    ap.add_argument("--out", default=PAGE)
    ap.add_argument("--allow-stale", action="store_true")
    a = ap.parse_args()

    today = datetime.now(SH).date()
    since = (today - timedelta(days=30)).isoformat()
    if a.data_dir:
        snap = json.load(open(os.path.join(a.data_dir, "snapshot.json")))
        de = json.load(open(os.path.join(a.data_dir, "price_history_de.json")))
        nl = json.load(open(os.path.join(a.data_dir, "price_history_nl.json")))
    else:
        snap = fetch_json(f"{BASE}/api/snapshot")
        de = fetch_json(f"{BASE}/api/price-history?since={since}")
        nl = fetch_json(f"{BASE}/api/price-history?market=nl&since={since}")

    data_day = sh_day(snap.get("publishedAt"))
    if not data_day:
        fail("snapshot has no publishedAt")
    end = date.fromisoformat(data_day)
    if not a.allow_stale and (today - end).days > 2:
        fail(f"price monitor data is stale: published {data_day}, today {today}")
    start = end - timedelta(days=7)
    window = list(day_range(start, end))
    NW = len(window)

    html = open(a.template, encoding="utf-8").read()
    errs = check_layout(html, "template")
    if errs:
        fail("template is not the confirmed new layout:\n  " + "\n  ".join(errs))
    tpl_day = template_date(html)

    # ---- advice block: keep handwritten advice, and label it when it belongs to another date
    rec = re.search(r'<section class="recs"([^>]*)>', html)
    if rec:
        m = re.search(r'data-recs-date="(\d{4}-\d\d-\d\d)"', rec.group(1))
        recs_day = m.group(1) if m else tpl_day
        if not m:
            html = html[:rec.start()] + f'<section class="recs" data-recs-date="{recs_day}"' + html[rec.start() + len('<section class="recs"'):]
        # Keep last week's handwritten advice, but say which date it belongs to.
        html = re.sub(r'<p class="recs-stale">.*?</p>', '', html, count=1, flags=re.S)
        if recs_day != data_day:
            note = (f'<p class="recs-stale">以下建议基于 {recs_day} 的数据，尚未按 {data_day} 更新。</p>')
            html = re.sub(r'(<section class="recs"[^>]*>\s*<h2>给 Zendure 的建议</h2>)',
                          lambda mm: mm.group(1) + note, html, count=1)
            if 'class="recs-stale"' not in html:
                fail("could not place the advice date note")
            if ".recs-stale" not in html:
                html = html.replace("</style>", ".recs-stale { font-size: 12.5px; color: #5c6770; margin: 0 0 6px; }\n</style>", 1)

    prods = {p["id"]: p for p in snap["products"]}
    problems = []
    info = {}  # (sku, market) -> dict

    def market_data(sku, market):
        p = prods.get(sku)
        if p is None:
            problems.append(f"{sku} not in snapshot")
            return None
        if market == "de":
            cmp_price = p.get("price")
            cmp_day = sh_day(p.get("updated"))
            hist = de["products"].get(sku, {})
            cmp_hist = series_map(hist.get("idealo"))
        else:
            nlm = (p.get("markets") or {}).get("nl") or {}
            cmp_price = nlm.get("price")
            cmp_day = sh_day(nlm.get("updated"))
            hist = nl["products"].get(sku, {})
            cmp_hist = series_map(hist.get("comparison"))
        off_hist = series_map(hist.get("official"))
        base, st, cap, err = official(p, market, data_day)
        d = {
            "base": base, "st": st, "cap": cap, "err": err,
            "cmp": cmp_price, "cmp_day": cmp_day,
            "cmp_series": [cmp_hist.get(x) for x in window],
            "off_series": [off_hist.get(x) for x in window],
        }
        if base is None:
            # Today's official price is not available: do not draw an official trend either.
            d["off_series"] = [None] * NW
        if cmp_price is None:
            problems.append(f"{sku} {market}: no comparison price")
        info[(sku, market)] = d
        return d

    def market_cells(sku, market, nls):
        d = market_data(sku, market)
        if d is None:
            return None
        c = " nls" if nls else ""
        out = []
        base, cmp_price = d["base"], d["cmp"]
        if base is None:
            out.append(f'<td class="miss{c}">{"未公开" if d["st"] == "no-public-price" else "未取到"}</td>')
        else:
            out.append(f'<td class="p base{c}">{fmt(base)}</td>')
        if cmp_price is None:
            out.append('<td class="miss">未取到</td>')
        else:
            stale = market == "nl" and d["cmp_day"] and d["cmp_day"] != data_day
            tag = f'<em class="st">{md(d["cmp_day"])}</em>' if stale else ""
            out.append(f'<td class="p today">{fmt(cmp_price)}{tag}</td>')
        if base is None or cmp_price is None:
            out.append('<td class="c"><span class="na">—</span></td><td class="c"><span class="na">—</span></td>')
        else:
            g = cmp_price - base
            if abs(g) < 0.005:
                out.append('<td class="c"><span class="flat">0.00</span></td><td class="c"><span class="flat">0.0%</span></td>')
            else:
                out.append(f'<td class="c"><span class="{cls_of(g)}">{signed(g)}</span></td>'
                           f'<td class="c"><span class="gpct"><b>{pct(g / base * 100)}</b></span></td>')
        out.append(trend_cell(d["off_series"], sku, market, "off", window))
        out.append(trend_cell(d["cmp_series"], sku, market, "cmp", window))
        return "".join(out)

    order = []

    def rebuild_row(row):
        tds = list(TD_RE.finditer(row))
        sku = None
        for t in tds:
            si = svg_info(t.group(2))
            if si and si[0]:
                sku = si[0]
                break
        if not sku:
            fail("a SKU row has no sparkline to identify the product")
        order.append(sku)
        prefix = row[:tds[2].start()]
        de_cells = market_cells(sku, "de", False)
        last = tds[-1]
        if "none" in last.group(1) and 'colspan="6"' in last.group(1):
            nl_cells = last.group(0)
        else:
            nl_cells = market_cells(sku, "nl", True)
        if de_cells is None or nl_cells is None:
            return row
        return prefix + de_cells + nl_cells + "</tr>"

    new_html = ROW_RE.sub(lambda m: rebuild_row(m.group(0)), html)
    if problems:
        fail("data problems: " + "; ".join(problems))

    D, S = md(data_day), md(start.isoformat())

    # ---- dates in title, subtitle, meta, headers
    new_html = re.sub(r"(<title>[^<]*· )\d{4}-\d\d-\d\d(</title>)", rf"\g<1>{data_day}\g<2>", new_html)
    new_html = re.sub(r"(<b>)\d{4}-\d\d-\d\d( 更新</b>)", rf"\g<1>{data_day}\g<2>", new_html)
    new_html = re.sub(r"(德国 )\d\d-\d\d → \d\d-\d\d( · 荷兰 )\d\d-\d\d → \d\d-\d\d", rf"\g<1>{S} → {D}\g<2>{S} → {D}", new_html)
    new_html = re.sub(r"(各自官网，<b>)\d\d-\d\d(</b> 采集）)", rf"\g<1>{D}\g<2>", new_html)
    new_html = re.sub(r"(thuisbatterijgids，)\d\d-\d\d(）)", rf"\g<1>{D}\g<2>", new_html)
    new_html = re.sub(r"(基准价<br>官网 )\d\d-\d\d", rf"\g<1>{D}", new_html)
    new_html = re.sub(r"(今日比价价<br>Idealo )\d\d-\d\d", rf"\g<1>{D}", new_html)
    new_html = re.sub(r"(今日比价价<br>比价 )\d\d-\d\d", rf"\g<1>{D}", new_html)
    new_html = re.sub(r"((?:官网|比价)走势 · 周增减<br>)\d\d-\d\d → \d\d-\d\d", rf"\g<1>{S} → {D}", new_html)

    # ---- footer
    def short(sku):
        return SHORT.get(sku, sku)

    def join_brand(skus, sep="、"):
        """Name the brand once per run of consecutive SKUs: 安克 BP2700 / BP5000, EcoFlow Stream 5000、STREAM AC 5000."""
        groups = []
        for s in skus:
            b = s.split("-")[0]
            nm = short(s)
            if groups and groups[-1][0] == b:
                groups[-1][1].append(nm.split(" ", 1)[1] if " " in nm else nm)
            else:
                groups.append((b, [nm]))
        return "、".join(sep.join(v) if len(v) > 1 else v[0] for _, v in groups)

    nl_skus = [s for s in order if (s, "nl") in info]
    nl_fresh = [s for s in nl_skus if info[(s, "nl")]["cmp_day"] == data_day]
    nl_stale = [s for s in nl_skus if s not in nl_fresh]
    win = f"<b>数据窗口：</b>德国 {S} → {D}；荷兰官网 {S} → {D}；"
    if not nl_stale:
        win += f"荷兰比价价 {S} → {D}。"
    else:
        last_days = sorted({info[(s, 'nl')]['cmp_day'] or '' for s in nl_stale})
        win += f"荷兰比价价 {S} → {D} 仅 {len(nl_fresh)} 款"
        if nl_fresh:
            win += f"（{join_brand(nl_fresh, " / ")}）"
        win += "有数据，"
        parts = []
        for ld in last_days:
            grp = [s for s in nl_stale if (info[(s, "nl")]["cmp_day"] or "") == ld]
            ldm = md(ld) if ld else "未知日期"
            parts.append(f"其余 {len(grp)} 款荷兰比价最后一次取到为 {ldm}，页面以 {ldm} 价格列出并标注日期，其周增减为 {S} → {ldm}（标「至{ldm}」）")
        win += "；".join(parts) + "。"

    def miss_reason(sku, market):
        d = info[(sku, market)]
        if d["st"] == "no-public-price":
            return "官网未公开售价"
        if d["err"] and "URL missing" in d["err"]:
            return "缺官网链接"
        if d["st"] == "stale" and d["cap"]:
            return f"本次未取到，仅留 {md(d['cap'])} 旧报价"
        return "未取到"

    def join_items(skus, items):
        out, prev = [], None
        for s, it in zip(skus, items):
            b = s.split("-")[0]
            if prev == b and " " in short(s) and it.startswith(BRAND_CN.get(b, "") + " "):
                it = it.split(" ", 1)[1]
            out.append(it)
            prev = b
        return "、".join(out)

    miss_txt = []
    for market, label in (("de", "德国"), ("nl", "荷兰")):
        items = []
        ms = [s for s in order if (s, market) in info and info[(s, market)]["base"] is None]
        # Marstek pair wording as on the 2026-12-24 page
        mar = [s for s in ms if s.startswith("marstek-") and info[(s, market)]["st"] == "no-public-price"]
        done = False
        for s in ms:
            if s in mar:
                if done:
                    continue
                done = True
                items.append("Marstek 两款（官网未公开售价）" if len(mar) == 2 else f"{short(s)}（官网未公开售价）")
                continue
            nm = short(s)
            if market == "de" and s.startswith("anker-"):
                nm = nm  # keep brand
            why = miss_reason(s, market)
            items.append(nm if why == "未取到" else f"{nm}（{why}）")
        miss_txt.append(f"{label} " + (join_items(ms, items) if items else "无"))
    no_nl_ids = [s for s in order if (s, "nl") not in info]
    miss_line = "<b>官网价未取到</b>（未用比价价或旧报价代替）：" + "；".join(miss_txt) + "。"
    if no_nl_ids:
        miss_line += "荷兰" + join_brand(no_nl_ids) + " 无荷兰比价记录。"

    inc = {"de": [], "nl": []}
    partial_calc = {"de": [], "nl": []}
    for market in ("de", "nl"):
        for s in order:
            if (s, market) not in info:
                continue
            ser = info[(s, market)]["off_series"]
            pts = [(i, v) for i, v in enumerate(ser) if v is not None]
            if pts and len(pts) < NW:
                days = "、".join(md(window[i]) for i, _ in pts)
                inc[market].append((s, len(pts), days))
                if ser[0] is not None and len(pts) >= 2:
                    partial_calc[market].append(s)
    inc_line = ""
    if inc["de"] or inc["nl"]:
        segs = []
        for market, label in (("de", "德国"), ("nl", "荷兰")):
            if not inc[market]:
                continue
            by = {}
            for s, n, days in inc[market]:
                by.setdefault((n, days), []).append(s)
            segs.append(label + " " + "，".join(
                f"{join_brand(v)} 仅 {n} 天（{days}）" for (n, days), v in by.items()))
        inc_line = "<b>官网走势不完整：</b>" + "；".join(segs) + "。"
        extra = []
        for market, label in (("de", "德国"), ("nl", "荷兰")):
            if partial_calc[market]:
                extra.append(f"{label} {join_brand(partial_calc[market])} 的官网周增减按 {S} 与 {D} 两个有数据日计算"
                             if all(info[(x, market)]["off_series"][-1] is not None for x in partial_calc[market])
                             else f"{label} {join_brand(partial_calc[market])} 的官网周增减按 {S} 与窗口内最后一个有数据日计算")
        if extra:
            inc_line += "；".join(extra) + "。"

    pub = sh_minute(snap["publishedAt"])
    footer = (
        "<footer>\n"
        f"<b>口径：</b>基准价 = 官网价（德国、荷兰各自官网，{D} 采集）；今日比价价 = {D} 比价价（德国 Idealo 比价最低价，荷兰 thuisbatterijgids）。"
        "差额 = 今日比价价相对官网价，表示比价渠道比官网低/高多少，不是一周自身涨跌。"
        f"周增减 = 从窗口起点 {S} 到窗口内最后一个有数据日的金额与百分比（绿跌、橙涨、灰平），与差额无关；起点没有数据或只有一天数据时为 —。"
        "比价走势缩略图 = 每日比价价（实线），官网走势缩略图 = 每日官网价（虚线）；均按各 SKU、各条线自身一周最低–最高缩放，只看形状；"
        "空心点 = 该线第一个有数据日，实心点 = 最后一个有数据日，虚横线 = 第一个有数据日的价格；缺数据的日期断开不连线。<br>\n"
        f"{win}<br>\n{miss_line}<br>\n" + (f"{inc_line}<br>\n" if inc_line else "") +
        f"来源：竞品价格监控看板，快照发布于 {pub}（北京时间） · 数据日期 {data_day}。\n</footer>"
    )
    if not re.search(r"<footer>.*?</footer>", new_html, re.S):
        fail("template has no footer")
    new_html = re.sub(r"<footer>.*?</footer>", lambda _: footer, new_html, flags=re.S)

    errs = check_layout(new_html, "output")
    if errs:
        fail("generated page failed the structure check:\n  " + "\n  ".join(errs))

    with open(a.out, "w", encoding="utf-8") as f:
        f.write(new_html)
    print(f"wrote {a.out}: data day {data_day}, window {start}..{end}")


if __name__ == "__main__":
    main()
