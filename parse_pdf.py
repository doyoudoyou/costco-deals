"""Parse the official Costco Taiwan coupon booklet (PDF) into product records.

Layout: every product is a grid cell whose top-left holds brand / name / spec /
ITEM number and whose right side holds the price stack  original, -discount, $sale.
"""
import datetime
import re
import unicodedata

import pdfplumber

NUM = r"\d{1,3}(?:,\d{3})*|\d+"
DATE = re.compile(r"(20\d\d)\s*/\s*(\d\d)\s*/\s*(\d\d)")


def norm(s):
    return unicodedata.normalize("NFKC", s).strip()


def to_int(s):
    return int(s.replace(",", "").replace("$", "").replace("-", ""))


def lines_of(words):
    """Group words into visual text lines, split where the horizontal gap is large.

    Digits sit ~1pt off the CJK baseline, so rows are clustered by tolerance first
    and only then ordered left to right.
    """
    rows = []
    for w in sorted(words, key=lambda w: w["bottom"]):
        if rows and w["bottom"] - rows[-1][-1]["bottom"] < 2.5:
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for row in rows:
        cur = None
        for w in sorted(row, key=lambda w: w["x0"]):
            if cur and -3 <= w["x0"] - cur["x1"] < 9 and abs(cur["size"] - w["size"]) < 1.2:
                gap = " " if w["x0"] - cur["x1"] > 1 else ""
                cur["text"] += gap + w["text"]
                cur["x1"] = w["x1"]
            else:
                cur = dict(w)
                out.append(cur)
    for ln in out:
        ln["text"] = norm(ln["text"])
    return sorted(out, key=lambda l: (l["top"], l["x0"]))


def bands(lines):
    """Date headers on a page: one page may stack two waves (weekday block above)."""
    out = []
    for l in sorted(lines, key=lambda l: l["top"]):
        if "優惠期間" not in l["text"]:
            continue
        near = " ".join(n["text"] for n in sorted(lines, key=lambda n: n["x0"]) if abs(n["top"] - l["top"]) < 8)
        dates = sorted({"-".join(m) for m in DATE.findall(near)})
        if len(dates) < 2:
            continue
        out.append({"top": l["top"], "start": dates[0], "end": dates[-1], "weekday": datetime.date.fromisoformat(dates[-1]).weekday() == 4})
    return out


def find_anchors(lines):
    """One anchor per product, at its Chinese-name line(s)."""
    names = [l for l in lines if 11.5 <= l["size"] <= 14.5 and re.search(r"[一-鿿A-Za-z]", l["text"])
             and not re.search(r"優惠期間|活動數量|加檔優惠|省下|活動售價|平日限定|週六及週日|特別提醒", l["text"])]
    anchors = []
    for l in names:
        for a in anchors:  # continuation of a multi-line name
            if abs(a["x0"] - l["x0"]) < 4 and 0 <= l["top"] - a["end"] < 6:
                a["name"] += " " + l["text"]
                a["end"] = l["bottom"]
                break
        else:
            anchors.append({"x0": l["x0"], "top": l["top"], "end": l["bottom"], "name": l["text"]})
    for a in anchors:  # brand line sits just above the name
        brand = [l for l in lines if abs(l["x0"] - a["x0"]) < 4 and 0 <= a["top"] - l["bottom"] < 5 and l["size"] < 10]
        a["brand"] = brand[0]["text"] if brand else ""
        a["y"] = brand[0]["top"] if brand else a["top"]
    # snap anchors of the same grid row to a common top
    rows = []
    for a in sorted(anchors, key=lambda a: a["y"]):
        if rows and a["y"] - rows[-1][0]["y"] < 45:
            rows[-1].append(a)
        else:
            rows.append([a])
    for row in rows:
        top = min(a["y"] for a in row)
        for a in row:
            a["row"] = top
            a["lines"], a["prices"] = [], []
    return anchors


def owner(anchors, x, y):
    cands = [a for a in anchors if a["x0"] <= x + 6 and a["row"] <= y + 4]
    if not cands:
        return None
    row = max(a["row"] for a in cands)
    return max((a for a in cands if a["row"] == row), key=lambda a: a["x0"])


def price_stacks(words):
    """Find (original, discount, sale) triples; big numbers right-aligned in a column."""
    big = [dict(w, text=norm(w["text"])) for w in words if w["size"] >= 14]
    stacks = []
    for d in big:
        if d["text"] == "-":  # minus sign drawn separately from the digits
            nxt = [w for w in big if abs(w["top"] - d["top"]) < 6 and -3 < w["x0"] - d["x1"] < 8]
            if not nxt:
                continue
            d = dict(nxt[0], text="-" + nxt[0]["text"], x0=d["x0"])
        if not re.fullmatch(rf"-({NUM})", d["text"]):
            continue

        def near(dy_lo, dy_hi):
            c = [w for w in big if re.fullmatch(rf"\$?({NUM})", w["text"])
                 and abs(w["x1"] - d["x1"]) < 9 and dy_lo < w["top"] - d["top"] < dy_hi]
            return min(c, key=lambda w: abs(w["top"] - d["top"])) if c else None

        orig, sale = near(-40, -6), near(6, 45)
        if orig and sale:
            o, dis, s = to_int(orig["text"]), to_int(d["text"]), to_int(sale["text"])
            if o - dis == s:  # self-check: reject mis-paired numbers
                stacks.append({"orig": o, "off": dis, "price": s, "x": orig["x0"], "y": orig["top"],
                               "x1": sale["x1"], "bottom": sale["bottom"]})
    return stacks


def parse_page(page):
    words = page.extract_words(extra_attrs=["size"], x_tolerance=1.5)
    all_lines = lines_of(words)
    heads = bands(all_lines)
    if not heads:
        return []
    lines = lines_of([w for w in words if w["size"] < 15])
    anchors = find_anchors(lines)
    for l in lines:
        a = owner(anchors, l["x0"], l["top"])
        if a:
            a["lines"].append(l)
    for p in price_stacks(words):
        a = owner(anchors, p["x1"] - 12, p["y"])
        if a:
            a["prices"].append(p)

    items = []
    for a in anchors:
        texts = [l["text"] for l in a["lines"]]
        flat = " ".join(texts)
        codes, spec, english = [], [], []
        seen_name = False
        for l in sorted(a["lines"], key=lambda l: (l["top"], l["x0"])):
            t = l["text"]
            if l["top"] < a["end"] - 1:
                continue
            if "ITEM" in t:
                codes += re.findall(r"(?<!\d)\d{4,7}(?!\d)", t.split("ITEM", 1)[1])
                seen_name = True
                continue
            if abs(l["x0"] - a["x0"]) > 60 or l["size"] >= 11 or re.search(r"線上購物|僅限|商品實際|官網|陳列|實物|售價", t):
                continue
            multi = re.findall(r"(?<![\d,.])\d{5,7}(?![\d,.])", t)
            if multi and re.search(r"\(|▼", t):
                codes += multi
                spec.append(t)
            elif not seen_name and re.fullmatch(r"[A-Z0-9 &'+./:,()\-%!\"]+", t) and re.search(r"[A-Z]{3}", t) and not re.search(r"\d{3,}", t):
                english.append(t)
            elif not seen_name:
                spec.append(t)
        if not codes:  # codes printed above each price column (e.g. ▼149914)
            clean = re.sub(r"第\S*號", "", flat)  # drop licence numbers
            found = re.findall(r"▼\s*(\d{4,7})|(?<![\d,.])(\d{6,7})(?![\d,.])", clean)
            codes = [a or b for a, b in found]

        prices = sorted(a["prices"], key=lambda p: (p["y"], p["x"]))
        special = None
        if not prices:
            m = re.search(r"\$\s*([\d,]{2,})", " ".join(
                norm(w["text"]) for w in words if w["size"] >= 14 and owner(anchors, w["x0"], w["top"]) is a))
            if "活動售價" in flat and m:
                special = {"price": to_int(m.group(1)), "note": "專案活動售價"}
            elif "省下" in flat and m:
                special = {"off": to_int(m.group(1)), "note": "每公斤省下" if "公斤省下" in flat else "買二件省下"}
            else:
                continue
        p = prices[0] if prices else special
        per_kg = bool(prices) and any(
            "/公斤" in l["text"] for l in a["lines"])
        above = [h for h in heads if h["top"] <= a["row"] + 4]
        head = above[-1] if above else heads[0]
        items.append({
            "brand": a["brand"],
            "name": a["name"],
            "en": " ".join(english),
            "spec": " ".join(spec)[:160],
            "codes": list(dict.fromkeys(codes)),
            "orig": p.get("orig"),
            "off": p.get("off"),
            "price": p.get("price"),
            "multi": len(prices) > 1,
            "note": p.get("note", ""),
            "online_only": "僅限好市多" in flat,
            "per_kg": per_kg,
            "band": head,
        })
    return items


def parse(path):
    waves, items = {}, []
    with pdfplumber.open(path) as pdf:
        for n, page in enumerate(pdf.pages):
            for it in parse_page(page):
                h = it.pop("band")
                wid = f"{h['start']}_{h['end']}"
                waves[wid] = {"id": wid, "start": h["start"], "end": h["end"], "weekday": h["weekday"]}
                it["wave"] = wid
                it["page"] = n + 1
                items.append(it)
    return sorted(waves.values(), key=lambda w: (w["start"], w["end"])), items
