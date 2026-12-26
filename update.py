"""Fetch the current official coupon booklet and write site/data.json.

Source: costco.com.tw/savings -> booklet PDF (ITEM numbers, list price, discount,
warehouse price, all waves) + the public product API (image, category).
Exits non-zero and leaves the old data untouched if anything looks wrong.
"""
import concurrent.futures
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import parse_pdf

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
CACHE = ROOT / "cache"
BASE = "https://www.costco.com.tw"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
TZ = datetime.timezone(datetime.timedelta(hours=8))
MIN_ITEMS = 40

# Official top-level category slug -> page category
SLUGS = {
    "Food-Dining": "食品飲料", "Health-Beauty": "健康美妝", "Appliances": "家電",
    "TVs-Electronics": "3C影音", "Electronics": "3C影音", "Computers": "3C影音",
    "Home-Kitchen": "居家廚房", "Furniture": "居家廚房", "Furniture-Bedding": "居家廚房",
    "Household": "日用清潔", "Household-Pet": "日用清潔", "Office": "其他",
    "Clothing-Accessories": "服飾配件", "Jewelry": "服飾配件", "Jewelry-Watches": "服飾配件",
    "Baby-Kids-Toys": "母嬰玩具", "Sports-Fitness": "運動戶外汽車", "Sports-Outdoors": "運動戶外汽車",
    "Tires-Auto": "運動戶外汽車", "Automotive": "運動戶外汽車", "Garden-Outdoor": "運動戶外汽車",
}
# Fallback for warehouse-only items; first match wins, so specific words come first.
# Wins over the official category (which follows campaigns/brands for these).
OVERRIDES = [
    ("食品飲料", r"火鍋片|威士忌|葡萄酒|可樂|馬卡龍|洋參片|牛奶|優格|優酪|梅酒"),
    ("日用清潔", r"紙巾|衛生紙"),
    ("健康美妝", r"治療器|熱敷墊"),
    ("居家廚房", r"毯"),
]
KEYWORDS = [
    ("母嬰玩具", r"紙尿褲|尿布|拉拉褲|安睡褲|嬰|兒童|寶寶|玩具|積木|奶粉.*成長"),
    ("日用清潔", r"衛生紙|面紙|濕紙巾|清潔|洗衣|洗碗|柔軟精|漂白|保鮮膜|垃圾袋|貓砂|寵物|狗|貓|除濕劑|電池|牙線"),
    ("健康美妝", r"膠囊|錠|益生|維他命|維生素|葉黃素|膠原|魚油|保健|人蔘|高麗蔘|滴雞精|面膜|乳霜|精華|眼霜|潤膚|洗髮|沐浴|牙膏|牙刷|隱形眼鏡|貼布|血壓|按摩|防曬|化妝|卸妝|成人紙|護墊|衛生棉"),
    ("家電", r"冰箱|洗衣機|乾衣機|烘衣|除濕機|清淨機|電鍋|電子鍋|微波爐|烤箱|氣炸|咖啡機|吸塵|洗地機|電扇|暖|熱水瓶|果汁機|調理機|瓦斯爐|黑晶爐|吹風機|電暖"),
    ("3C影音", r"電視|顯示器|螢幕|耳機|喇叭|聲道|充電|手機|平板|筆電|相機|唱盤|多媒體|印表"),
    ("服飾配件", r"外套|上衣|長褲|內衣|內褲|襪|鞋|皮帶|項鍊|戒指|鑽|手錶|背包|行李箱|太陽眼鏡"),
    ("居家廚房", r"鍋|刀|餐具|碗|保溫|杯|寢|被|枕|床|毯|毛巾|浴巾|收納|燈|濾水|濾芯|防潮箱"),
    ("運動戶外汽車", r"輪胎|機油|睡袋|露營|健身|自行車|救車|高爾夫"),
    ("食品飲料", r"米|麵|餅|茶|咖啡|酒|奶|肉|魚|蝦|雞|豬|牛|果|糖|巧克力|醬|油|湯|飲|堅果|蛋|菜|薯|丸|粥|鮑|燕"),
]


def fetch(url, tries=3):
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            if n == tries - 1:
                raise
        except OSError:
            if n == tries - 1:
                raise


def find_booklet():
    page = fetch(f"{BASE}/rest/v3/taiwan/cms/pages?pageType=ContentPage&pageLabelOrId=savings&lang=zh_TW&curr=TWD")
    links = re.findall(r"/mediapermalink/[\w-]*mvm[\w-]*pdf", page.decode("utf-8"), re.I)
    if not links:
        raise RuntimeError("官方優惠頁找不到優惠券 PDF 連結")
    return BASE + links[0]


def product(code):
    raw = fetch(f"{BASE}/rest/v2/taiwan/products/{code}?fields=FULL&lang=zh_TW&curr=TWD")
    if not raw:
        return None
    d = json.loads(raw)
    images = d.get("images") or []
    pick = next((i for i in images if i.get("format") == "product"), images[0] if images else None)
    url = pick["url"] if pick else ""
    return {
        "img": url if url.startswith("http") else (BASE + url if url else ""),
        "slug": next((c["url"].split("/")[1] for c in d.get("categories", [])
                      if c.get("url", "").split("/")[1:2] and c["url"].split("/")[1] in SLUGS), ""),
        "url": f"{BASE}/p/{code}",
    }


def categorize(item, info):
    for cat, rx in OVERRIDES:
        if re.search(rx, item["name"]):
            return cat
    if info and info["slug"]:
        return SLUGS[info["slug"]]
    text = item["name"] + " " + item["brand"]
    return next((cat for cat, rx in KEYWORDS if re.search(rx, text)), "其他")


def write_atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def main():
    SITE.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    booklet = find_booklet()
    pdf = fetch(booklet)
    if not pdf or not pdf.startswith(b"%PDF"):
        raise RuntimeError(f"下載的不是 PDF：{booklet}")
    pdf_path = CACHE / "booklet.pdf"
    write_atomic(pdf_path, pdf)
    waves, items = parse_pdf.parse(pdf_path)
    if len(items) < MIN_ITEMS or not waves:
        raise RuntimeError(f"只解析出 {len(items)} 項，PDF 版面可能改了；保留舊資料")

    cache_file = CACHE / "products.json"
    known = json.loads(cache_file.read_text("utf-8")) if cache_file.exists() else {}
    want = [i["codes"][0] for i in items if i["codes"] and i["codes"][0] not in known]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for code, info in zip(want, pool.map(lambda c: safe_product(c), want)):
            if info is not False:  # False = transient failure, retry next run
                known[code] = info
    write_atomic(cache_file, json.dumps(known, ensure_ascii=False).encode("utf-8"))

    seen = {}
    for it in items:
        info = next((known[c] for c in it["codes"] if known.get(c)), None)
        base = it["codes"][0] if it["codes"] else re.sub(r"\W", "", it["brand"] + it["name"])
        key = f"{it['wave']}:{base}"
        seen[key] = seen.get(key, 0) + 1
        it["id"] = key if seen[key] == 1 else f"{key}:{seen[key]}"
        it["cat"] = categorize(it, info)
        it["img"] = info["img"] if info else ""
        it["url"] = info["url"] if info else ""
        del it["page"]

    out = {
        "updated": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
        "source": booklet,
        "waves": waves,
        "items": items,
    }
    write_atomic(SITE / "data.json", json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print(f"OK: {len(items)} 項 / {len(waves)} 波段 / {sum(bool(i['img']) for i in items)} 張圖")


def safe_product(code):
    try:
        return product(code)
    except Exception as e:  # one bad product must not stop the daily update
        print(f"warn: {code}: {e}", file=sys.stderr)
        return False


if __name__ == "__main__":
    main()
