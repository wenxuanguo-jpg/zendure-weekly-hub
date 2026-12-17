#!/usr/bin/env python3
"""Rebuild price/index.html (逐 SKU 价格一页, 样稿 v3 layout) from the public price monitor API.

Data sources (public, no login):
  https://plug-in-energy-price-monitor.pages.dev/api/snapshot
  https://plug-in-energy-price-monitor.pages.dev/api/price-history?since=YYYY-MM-DD          (Germany)
  https://plug-in-energy-price-monitor.pages.dev/api/price-history?market=nl&since=YYYY-MM-DD (Netherlands)

The existing price/index.html is used as the template (layout, product images, names,
and the fit-to-width script are kept). Prices, differences, sparklines, the weekly
move beside each sparkline, and dates are rewritten. The weekly move is the comparison
price's own change from the window start to the window end (amount and percent). It is
not the 差额 against the official price. A missing endpoint stays "—"; it is not filled in.
The euro gap keeps its green/orange colors. The percent gap is normal text black for
both rises and falls; a flat percent stays gray.

Usage:
  python3 scripts/build_price_page.py                 # fetch live data, write price/index.html
  python3 scripts/build_price_page.py --data-dir DIR  # use snapshot.json, price_history_de.json,
                                                    # price_history_nl.json from DIR (offline test)
  python3 scripts/build_price_page.py --out FILE
Exits non-zero without writing if the data looks stale or incomplete.
"""
import argparse, json, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone

BASE = "https://plug-in-energy-price-monitor.pages.dev"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "price", "index.html")
SH = timezone(timedelta(hours=8))

BRAND_CN = {"anker": "安克", "ecoflow": "EcoFlow", "marstek": "Marstek", "zendure": "Zendure"}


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


def md(d):
    return d[5:]


def fmt(v):
    return f"{v:,.2f}"


def week_ends(series):
    """Return (start, end) for the sparkline window, or None when that move cannot be shown.

    The two prices are the first and last points of the same daily series drawn in the
    thumbnail. None if the window has fewer than two days, any day is missing, or the
    start price is 0 (the percent would be undefined). Callers must not substitute
    another price.
    """
    if not series or len(series) < 2 or any(v is None for v in series):
        return None
    start, end = series[0], series[-1]
    if not start:
        return None
    return start, end


def gap_pct_class(direction):
    """Class for 差额 %. Rises and falls are normal text black; a flat gap stays gray."""
    return "flat" if direction == "flat" else "gpct"


def week_span(ends, start_md=None, end_md=None):
    """HTML for the weekly comparison-price move: amount and percent, colored like 差额."""
    if not ends:
        # One element, no nested span, so a later rebuild can strip it in one match.
        return '<span class="wk na" title="窗口起点或终点没有比价价">—</span>'
    start, end = ends
    tip = f' title="{start_md} {fmt(start)} → {end_md} {fmt(end)}"' if start_md and end_md else ""
    d = end - start
    if abs(d) < 0.005:
        return f'<span class="wk flat"{tip}><b>0.00</b><i>0.0%</i></span>'
    pct = d / start * 100
    if d < 0:
        cls, amt, ps = "down", f"−{fmt(-d)}", f"−{abs(pct):.1f}%"
    else:
        cls, amt, ps = "up", f"+{fmt(d)}", f"+{pct:.1f}%"
    return f'<span class="wk {cls}"{tip}><b>{amt}</b><i>{ps}</i></span>'


def spark(sku, market, series):
    n = len(series)
    xs = [3.0 + (94.0 * i / (n - 1)) for i in range(n)] if n > 1 else [50.0]
    lo, hi = min(series), max(series)
    if hi == lo:
        ys = [11.0] * n
    else:
        ys = [3.0 + (hi - v) / (hi - lo) * 16.0 for v in series]
    if series[-1] < series[0]:
        color = "#0f7b4f"
    elif series[-1] > series[0]:
        color = "#c2410c"
    else:
        color = "#6b7280"
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    data = ",".join(('%g' % v) for v in series)
    out = [f'<svg class="sp" width="80" height="18" viewBox="0 0 100 22" data-sku="{sku}" data-market="{market}" data-series="{data}">']
    if hi != lo:
        out.append(f'<line x1="3" x2="97" y1="{ys[0]:.1f}" y2="{ys[0]:.1f}" stroke="#d1d5db" stroke-width="0.8" stroke-dasharray="2 2"/>')
    out.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>')
    out.append(f'<circle cx="{xs[0]:.1f}" cy="{ys[0]:.1f}" r="2" fill="#fff" stroke="{color}" stroke-width="1.2"/>')
    out.append(f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="2.4" fill="{color}"/>')
    out.append('</svg>')
    return "".join(out)


def day_range(a, b):
    d = a
    while d <= b:
        yield d.isoformat()
        d += timedelta(days=1)


def window_series(points, start, end):
    pts = {p["day"]: p["price"] for p in points if p.get("price") is not None}
    alld = sorted(pts)
    out = []
    for dd in day_range(start, end):
        if dd in pts:
            out.append(pts[dd])
        else:
            prev = [x for x in alld if x < dd]
            out.append(pts[prev[-1]] if prev else None)
    return out


def official(p, market, data_day):
    """Return (price or None, status, old_capture_day or None). Old retained quotes are not used."""
    if market == "de":
        o = p.get("officialPrice") or {}
    else:
        o = ((p.get("markets") or {}).get("nl") or {}).get("officialPrice") or {}
    st = o.get("status")
    cap = o.get("capturedAt")
    if st == "verified" and o.get("price") is not None:
        if cap and len(cap) > 10 and sh_day(cap) == data_day:
            return o["price"], "ok", None
        if cap and len(cap) == 10 and cap == data_day:
            return o["price"], "ok", None
        return None, "stale", (sh_day(cap) if cap else None)
    if st == "no-public-price":
        return None, "no-public-price", None
    return None, "missing", None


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
        sys.exit("snapshot has no publishedAt")
    end = date.fromisoformat(data_day)
    if not a.allow_stale and (today - end).days > 2:
        sys.exit(f"price monitor data is stale: published {data_day}, today {today}")
    de_start = end - timedelta(days=7)

    # NL comparison history starts later; window starts the day after de_start, or the first NL day if later.
    nl_days = sorted({p["day"] for v in nl["products"].values() for p in v.get("comparison", [])})
    nl_start = de_start + timedelta(days=1)
    nl_first_after = [d for d in nl_days if d >= nl_start.isoformat()]
    if nl_first_after and nl_first_after[0] > nl_start.isoformat() and nl_first_after[0] <= data_day:
        # keep going from the planned start; gaps are forward filled only if earlier data exists
        pass

    html = open(a.template, encoding="utf-8").read()
    prods = {p["id"]: p for p in snap["products"]}

    # previous dates shown in the template
    m = re.search(r'比价走势(?: · 周增减)?<br>(\d\d-\d\d) → (\d\d-\d\d)</th>', html)
    if not m:
        sys.exit("template is missing the 比价走势 header")
    old_de_start, old_end = m.group(1), m.group(2)

    missing_notes = {"de": [], "nl": []}
    problems = []

    def build_market(sku, market, chunk_cells):
        p = prods.get(sku)
        if p is None:
            problems.append(f"{sku} not in snapshot")
            return None
        if market == "de":
            today_price = p.get("price")
            raw = window_series(de["products"].get(sku, {}).get("idealo", []), de_start, end)
        else:
            today_price = ((p.get("markets") or {}).get("nl") or {}).get("price")
            raw = window_series(nl["products"].get(sku, {}).get("comparison", []), nl_start, end)
        # Week move is decided on the raw window, before any gap is dropped or replaced.
        ends = week_ends(raw)
        series = raw
        if today_price is None:
            problems.append(f"{sku} {market}: no comparison price")
        if any(v is None for v in series):
            problems.append(f"{sku} {market}: incomplete history")
            series = [v for v in series if v is not None] or [today_price]
        base, st, old_cap = official(p, market, data_day)
        if base is None:
            label = "未公开" if st == "no-public-price" else "未取到"
            brand = BRAND_CN.get(sku.split("-")[0], sku.split("-")[0])
            missing_notes[market].append((sku, brand, st, old_cap))
        return base, today_price, series, st, ends

    rows = re.findall(r'<tr class="sku">.*?</tr>', html, re.S)
    new_html = html
    for row in rows:
        new_row = row
        for svg_m in list(re.finditer(r'<svg class="sp".*?</svg>', row, re.S)):
            sku, market = re.search(r'data-sku="([^"]+)" data-market="(\w+)"', svg_m.group(0)).groups()
            res = build_market(sku, market, None)
            if res is None:
                continue
            base, tp, series, st, ends = res
            # locate the market block: from the base/miss cell before this svg to the end of the svg cell
            before = new_row[:new_row.find(svg_m.group(0))]
            # cells of this market are the last 4 <td> before the svg
            tds = list(re.finditer(r'<td([^>]*)>(.*?)</td>', before, re.S))
            cells = tds[-4:]
            start_pos = cells[0].start()
            end_pos = new_row.find(svg_m.group(0))
            nls = ' nls' if market == 'nl' else ''
            if base is None:
                base_td = f'<td class="miss{nls}">{"未公开" if st == "no-public-price" else "未取到"}</td>'
                diff_td = '<td class="c"><span class="na">—</span></td>'
                pct_td = '<td class="c"><span class="na">—</span></td>'
            else:
                base_td = f'<td class="p base{nls}">{fmt(base)}</td>'
                d = tp - base
                pct = d / base * 100
                if abs(d) < 0.005:
                    cls, ds, ps = "flat", "0.00", "0.0%"
                elif d < 0:
                    cls, ds, ps = "down", f"−{fmt(-d)}", f"−{abs(pct):.1f}%"
                else:
                    cls, ds, ps = "up", f"+{fmt(d)}", f"+{pct:.1f}%"
                diff_td = f'<td class="c"><span class="{cls}">{ds}</span></td>'
                # 差额 % is black for both rises and falls. Flat stays gray. Euro gap keeps cls.
                pct_cls = gap_pct_class(cls)
                pct_td = (f'<td class="c"><span class="{pct_cls}">{ps}</span></td>' if cls == "flat"
                          else f'<td class="c"><span class="{pct_cls}"><b>{ps}</b></span></td>')
            block = f'{base_td}<td class="p today">{fmt(tp)}</td>{diff_td}{pct_td}<td class="spc">'
            tail = new_row[end_pos + len(svg_m.group(0)):]
            tail = re.sub(r'^\s*<span class="wk\b.*?</span>', '', tail, count=1, flags=re.S)
            start_md = md(de_start.isoformat()) if market == "de" else md(nl_start.isoformat())
            new_row = new_row[:start_pos] + block + spark(sku, market, series) + week_span(ends, start_md, md(data_day)) + tail
        new_html = new_html.replace(row, new_row, 1)

    if ".gpct " not in new_html and ".gpct{" not in new_html:
        new_html = new_html.replace(
            ".down { color: #0f7b4f; }",
            ".down { color: #0f7b4f; } .gpct { color: #1d2433; }",
            1)

    if problems:
        sys.exit("data problems, page not written: " + "; ".join(problems))

    # dates
    D, S, NS = md(data_day), md(de_start.isoformat()), md(nl_start.isoformat())
    new_html = re.sub(r'(基准价 = <b>官网价</b>（德国、荷兰各自官网，<b>)\d\d-\d\d(</b> 采集）)', rf'\g<1>{D}\g<2>', new_html)
    new_html = re.sub(r'(德国 Idealo 最低价 · 荷兰 thuisbatterijgids，)\d\d-\d\d(）)', rf'\g<1>{D}\g<2>', new_html)
    new_html = re.sub(r'官网 \d\d-\d\d<', f'官网 {D}<', new_html)
    new_html = re.sub(r'(今日比价价<br>Idealo )\d\d-\d\d', rf'\g<1>{D}', new_html)
    new_html = re.sub(r'(今日比价价<br>比价 )\d\d-\d\d', rf'\g<1>{D}', new_html)
    new_html = re.sub(
        r'比价走势(?: · 周增减)?<br>\d\d-\d\d → \d\d-\d\d(</th><th class="nls">)',
        rf'比价走势 · 周增减<br>{S} → {D}\1', new_html, count=1)
    new_html = re.sub(
        r'比价走势(?: · 周增减)?<br>\d\d-\d\d → \d\d-\d\d(</th>\s*</tr>)',
        rf'比价走势 · 周增减<br>{NS} → {D}\1', new_html, count=1)

    # footer
    def note(market):
        parts = []
        for sku, brand, st, old_cap in missing_notes[market]:
            parts.append(sku)
        return parts
    names = {}
    for row in rows:
        sku = re.search(r'data-sku="([^"]+)"', row).group(1)
        nm = re.search(r'<td class="nm">(.*?)<span', row).group(1)
        names[sku] = nm

    def describe(market):
        items = []
        for sku, brand, st, old_cap in missing_notes[market]:
            nm = names.get(sku, sku)
            if st == "no-public-price":
                why = "官网未公开售价"
            elif st == "stale" and old_cap:
                why = f"今日未取到，仅留 {md(old_cap)} 旧报价"
            else:
                why = "未取到"
            items.append(f"{brand + ' ' if brand not in nm else ''}{nm}（{why}）")
        return items

    de_missing = describe("de")
    nl_missing = describe("nl")
    no_nl = []
    for row in rows:
        if '荷兰无此 SKU' in row:
            sku = re.search(r'data-sku="([^"]+)"', row).group(1)
            no_nl.append(names.get(sku, sku))
    foot2 = "官网价未取到（未用比价价或旧报价代替）："
    foot2 += "德国 " + ("、".join(de_missing) if de_missing else "无") + "；"
    foot2 += "荷兰 " + ("、".join(nl_missing) if nl_missing else "无") + "。"
    if no_nl:
        foot2 += "荷兰 " + "、".join(no_nl) + " 无荷兰比价记录。"
    foot2 += f"来源：竞品价格监控看板 {data_day} · 样稿 v3 版式，GitHub 自动更新。"
    footer = (f'<footer>口径：基准价 = 官网价（{D} 采集）；今日比价价 = {D} 比价价（德国 Idealo 比价最低价，荷兰 thuisbatterijgids）。'
              f'差额 = 今日比价价相对官网价，表示比价渠道比官网低/高多少，不是一周自身涨跌。'
              f'周增减 = 比价价从窗口起点到窗口终点的金额与百分比（绿跌、橙涨、灰平），与差额无关；起点或终点没有比价价时为 —。'
              f'缩略图 = 每日比价价，按各 SKU 自身一周最低–最高缩放，只看形状；空心点 = 窗口起点，实心点 = {D}，虚线 = 起点价；荷兰比价自 {NS} 起。'
              f'<br>{foot2}</footer>')
    # Keep the hand-written footnote while the set of missing official prices is unchanged.
    def missing_set(doc):
        out = set()
        for row in re.findall(r'<tr class="sku">.*?</tr>', doc, re.S):
            for svg_m in re.finditer(r'<svg class="sp".*?</svg>', row, re.S):
                sku, market = re.search(r'data-sku="([^"]+)" data-market="(\w+)"', svg_m.group(0)).groups()
                before = row[:row.find(svg_m.group(0))]
                last4 = list(re.finditer(r'<td([^>]*)>', before, re.S))[-4:]
                if last4 and 'miss' in last4[0].group(1):
                    out.add((sku, market))
        return out
    if missing_set(html) != missing_set(new_html):
        new_html = re.sub(r'<footer>.*?</footer>', lambda _: footer, new_html, flags=re.S)
    else:
        # same gaps: only roll the dates in the existing footnote
        fm = re.search(r'<footer>.*?</footer>', new_html, re.S)
        ft = fm.group(0)
        ft = ft.replace(old_end, D).replace(old_nl_start_unused, NS) if False else ft
        ft = re.sub(r'\d\d-\d\d(?= 采集)', D, ft)
        ft = re.sub(r'(今日比价价 = )\d\d-\d\d', rf'\g<1>{D}', ft)
        ft = re.sub(r'(实心点 = )\d\d-\d\d', rf'\g<1>{D}', ft)
        ft = re.sub(r'(荷兰比价自 )\d\d-\d\d', rf'\g<1>{NS}', ft)
        ft = re.sub(r'(竞品价格监控看板 )\d{4}-\d\d-\d\d', rf'\g<1>{data_day}', ft)
        if '周增减 =' not in ft:
            ft = ft.replace(
                '不是一周自身涨跌。',
                '不是一周自身涨跌。周增减 = 比价价从窗口起点到窗口终点的金额与百分比（绿跌、橙涨、灰平），与差额无关；起点或终点没有比价价时为 —。',
                1)
        new_html = new_html[:fm.start()] + ft + new_html[fm.end():]

    with open(a.out, "w", encoding="utf-8") as f:
        f.write(new_html)
    print(f"wrote {a.out}: data day {data_day}, DE window {de_start}..{end}, NL window {nl_start}..{end}")


if __name__ == "__main__":
    main()
