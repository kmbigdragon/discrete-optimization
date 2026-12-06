"""
Tải bảng giá đất Hà Nội 2026 (Nghị quyết 52/2025/NQ-HĐND, áp dụng từ 01/01/2026)
theo từng tuyến đường / đoạn đường, cho các khu vực giá thuộc vùng nghiên cứu.

Nguồn tra cứu (đã số hóa từ phụ lục của Nghị quyết):
    https://dulieuphapluat.vn/cong-cu/gia-dat/ha-noi/khu-vuc-<k>.html?page=<p>

Kết quả: data/landprice_hn2026.csv với các cột
    zone, street, segment, land_type, vt1, vt2, vt3, vt4      (đồng/m²)
và data/landprice_zones.json: danh sách phường của từng khu vực.

Chạy một lần (đã có sẵn file CSV trong data/ thì không cần chạy lại):
    python src/fetch_landprice.py
"""
import html
import json
import re
import time
from pathlib import Path

import pandas as pd
import requests

from config import DATA_DIR, PRICE_ZONES

BASE = "https://dulieuphapluat.vn/cong-cu/gia-dat/ha-noi/khu-vuc-{k}.html"
HEADERS = {"User-Agent": "Mozilla/5.0 (research script; max-flow course project)"}

ROW_RE = re.compile(r"<tr\s*>(.*?)</tr>", re.S)
TD_RE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def _clean(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _num(s: str):
    s = _clean(s).replace(".", "")
    return int(s) if s.isdigit() else None


def parse_page(text: str, zone: int):
    rows = []
    for tr in ROW_RE.findall(text):
        tds = TD_RE.findall(tr)
        if len(tds) != 6:
            continue
        name_seg = _clean(tds[0])
        if "·" in name_seg:
            street, seg = [p.strip() for p in name_seg.split("·", 1)]
        else:
            street, seg = name_seg, ""
        rows.append(dict(zone=zone, street=street, segment=seg,
                         land_type=_clean(tds[1]),
                         vt1=_num(tds[2]), vt2=_num(tds[3]),
                         vt3=_num(tds[4]), vt4=_num(tds[5])))
    return rows


def fetch_zone(zone: int, pause=0.6):
    s = requests.Session()
    r = s.get(BASE.format(k=zone), headers=HEADERS, timeout=60)
    r.raise_for_status()
    text = r.text
    pages = [int(p) for p in re.findall(r"\?page=(\d+)", text)]
    n_pages = max(pages) if pages else 1
    m = re.search(r"Khu Vực %d của bảng giá đất Thành phố Hà Nội gồm \d+ phường: ([^<]*)" % zone, text)
    wards = [w.strip().rstrip(".") for w in m.group(1).split(",")] if m else []
    rows = parse_page(text, zone)
    for p in range(2, n_pages + 1):
        time.sleep(pause)
        r = s.get(BASE.format(k=zone), params={"page": p}, headers=HEADERS, timeout=60)
        r.raise_for_status()
        rows += parse_page(r.text, zone)
    print(f"  khu vực {zone}: {n_pages} trang, {len(rows)} dòng giá, {len(wards)} phường")
    return rows, wards


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    all_rows, zones = [], {}
    for k in PRICE_ZONES:
        rows, wards = fetch_zone(k)
        all_rows += rows
        zones[k] = wards
    df = pd.DataFrame(all_rows).drop_duplicates()
    df.to_csv(DATA_DIR / "landprice_hn2026.csv", index=False, encoding="utf-8")
    (DATA_DIR / "landprice_zones.json").write_text(
        json.dumps(zones, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Đã lưu {len(df)} dòng -> {DATA_DIR / 'landprice_hn2026.csv'}")


if __name__ == "__main__":
    main()
