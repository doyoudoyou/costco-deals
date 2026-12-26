# 好市多賣場特價查詢（個人用、非官方）

資料來源：好市多台灣官網公開的優惠券 PDF 與商品頁。價格以賣場現場為準。

- 網頁：https://doyoudoyou.github.io/costco-deals/
- 每天早上 06:17（台北）由 GitHub Actions 自動更新；要立即重抓：Actions → update → Run workflow
- 本機執行：`pip install -r requirements.txt && python update.py && python serve.py`
- `python check_parse.py cache/booklet.pdf`：核對 PDF 上的 ITEM 編號是否都有解析到
