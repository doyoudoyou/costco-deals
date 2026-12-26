"""Coverage check: every ITEM number printed in the booklet must be in a parsed record."""
import collections
import re
import sys
import unicodedata

import pdfplumber

import parse_pdf

pdf_path = sys.argv[1]
waves, items = parse_pdf.parse(pdf_path)
print("items", len(items))
for w in waves:
    print(w, sum(i["wave"] == w["id"] for i in items))
with pdfplumber.open(pdf_path) as pdf:
    for n, page in enumerate(pdf.pages, 1):
        t = unicodedata.normalize("NFKC", " ".join(w["text"] for w in page.extract_words(x_tolerance=1.5)))
        printed = set()
        for chunk in re.findall(r"ITEM\s*((?:\d{4,7}[\s/]*)+)", t):
            printed |= set(re.findall(r"\d{4,7}", chunk))
        got = {c for i in items if i["page"] == n for c in i["codes"]}
        discounts = sum(1 for w in page.extract_words(extra_attrs=["size"]) if w["size"] >= 14 and w["text"].startswith("-"))
        rec = sum(i["page"] == n for i in items)
        print(f"page {n}: records {rec} discounts {discounts} missing {sorted(printed - got)}")
bad = [i for i in items if not i["codes"] or not i["name"] or not i["brand"]]
print("no codes/name/brand:", len(bad))
for i in bad:
    print("  ", i["page"], i["brand"], "|", i["name"], "|", i["price"], i["codes"])
for i in items:
    if i["per_kg"] or "公斤省" in i["note"] or len(i["codes"]) > 3:
        print(i["name"], i["codes"], i["orig"], i["off"], i["price"], i["per_kg"], i["note"])
