# Luồng cực đại: nút thắt cổ chai và kế hoạch mở rộng mạng giao thông trung tâm Hà Nội

Mô phỏng bằng Python và slide beamer cho đề tài *Áp dụng luồng cực đại trong xác định nút thắt cổ chai và tối ưu kế hoạch mở rộng mạng lưới giao thông trung tâm Hà Nội* (môn Tối ưu rời rạc).

- Mạng đường lấy từ **OpenStreetMap** bằng OSMnx (Boeing 2017, arXiv:1611.01890). Vùng nghiên cứu gồm 32 phường của các Khu vực giá đất 1, 2, 3 và 6 (178,6 km²). Sau xử lý còn 11.921 nút và 30.433 cung.
- Năng lực thông hành lấy theo **TCVN 13592:2022**, Bảng 4, đơn vị xcqđ/h.
- Chi phí giải phóng mặt bằng lấy theo **bảng giá đất Hà Nội 2026** (Nghị quyết 52/2025/NQ-HĐND).
- Thuật toán:
  - luồng cực đại / lát cắt cực tiểu: Edmonds–Karp và Dinic tự cài, so sánh với SciPy và NetworkX;
  - bài toán ngân sách tham số của **Fulkerson (1959)**, doi:10.1287/mnsc.5.4.472, giải bằng thuật toán đường đi ngắn nhất liên tiếp (SSP) và kiểm chứng bằng LP (HiGHS);
  - MILP cho số làn nguyên.

## Cấu trúc

```
main.tex              slide beamer (theo mẫu SPMM26), biên dịch ra main.pdf
GIAI_THICH_SLIDE.md   giải thích thuật ngữ, ý tưởng và từng trang slide
HUONG_DAN_THUYET_TRINH.md  kịch bản thuyết trình, phân bổ thời gian, câu hỏi dự kiến
HUS.png, TCT.png      logo dùng trong slide
src/
  config.py           mọi tham số: vùng nghiên cứu, năng lực, đơn giá, cầu Trần Hưng Đạo
  fetch_landprice.py  thu thập bảng giá đất 2026 -> data/landprice_hn2026.csv
  build_network.py    OSM -> đồ thị có năng lực, giá đất, chi phí -> data/network.pkl
  maxflow_algos.py    Edmonds–Karp, Dinic tự cài (Python thuần)
  flowtools.py        đọc mạng, kịch bản nguồn/đích, max-flow (SciPy), lát cắt
  expansion.py        bài toán Fulkerson: SSP tham số, LP, MILP
  run_analysis.py     chạy toàn bộ phân tích -> results/
  figures.py          vẽ hình F01–F09 -> figures/
data/                 dữ liệu đã tải (cache OSM, bảng giá đất, mạng đã dựng)
results/              results.json, run_log.txt, các kế hoạch mở rộng plan_*.csv
figures/              hình dùng trong slide
```

## Cài đặt

```bash
pip install -r requirements.txt
```

Trên Windows, chạy Python với `-X utf8` để in được tiếng Việt ra console.

## Chạy

Chạy từ thư mục gốc của project:

```bash
# 1. (tuỳ chọn) tải lại bảng giá đất; data/landprice_hn2026.csv đã có sẵn
python -X utf8 src/fetch_landprice.py

# 2. dựng mạng từ OSM (lần đầu tải qua Overpass, sau đó dùng cache data/osm_cache)
python -X utf8 src/build_network.py
#    chỉ tính lại giá đất và chi phí trên mạng đã lưu, không tải lại OSM:
python -X utf8 src/build_network.py --costs-only

# 3. phân tích: max-flow/min-cut, so sánh thuật toán, đường cong v(B), LP, MILP
python -X utf8 src/run_analysis.py           # đầy đủ (MILP có giới hạn 300 s mỗi bài)
python -X utf8 src/run_analysis.py --fast    # bỏ MILP và Edmonds–Karp tự cài

# 4. vẽ hình (có thể chỉ vẽ một số hình: s1, s2, wards, bench, curves, milp, AvsB ...)
python -X utf8 src/figures.py
python -X utf8 src/figures.py curves milp

# 5. biên dịch slide (pdflatex, gói vietnamese/T5)
latexmk -pdf main.tex
```

## Kịch bản

| Kịch bản | Nguồn | Đích |
|---|---|---|
| S1 | 228 nút ở biên vùng nghiên cứu (cửa ngõ) | 996 nút trong 8 phường lõi (KV1 trừ Tây Hồ) |
| S2 | 4.112 nút ở bờ đông (Long Biên, Bồ Đề, Phúc Lợi, Việt Hưng) | 7.581 nút ở bờ tây |
| Phường | từng phường trong 24 phường ngoài lõi | lõi |

## Kết quả chính

- **S1:** luồng cực đại bằng năng lực lát cắt, 92.700 xcqđ/h. Lát cắt có 36 cung, nằm quanh lõi trung tâm theo vành đai 2 và các cầu Long Biên, Chương Dương.
- **S2:** 19.200 xcqđ/h, đúng bằng tổng năng lực các cầu Vĩnh Tuy, Thanh Trì, Chương Dương và Long Biên.
- **Mở rộng S1, mô hình B (xây dựng + GPMB):**

  | Ngân sách | Luồng cực đại |
  |---|---|
  | 2.000 tỷ | 113.776 (+22,7%) |
  | 7.211 tỷ | 133.217 (+43,7%) |

  Với số làn nguyên (MILP), hai mức ngân sách này cho 110.900 và 129.300.
- **Mô hình A và mô hình B:** khi tính GPMB ngay lúc lập kế hoạch, chi phí đạt cùng mức tăng năng lực giảm 8–27%.
- **S2:** mở rộng các cầu hiện có tốn 124–342 tỷ cho mỗi 1.000 xcqđ/h. Cầu Trần Hưng Đạo tốn 1.478 tỷ cho mỗi 1.000 xcqđ/h và chỉ được chọn sau khi các cầu hiện có đã mở rộng hết.

## Giả định cần lưu ý

Các giả định dưới đây đều sửa được trong `src/config.py`.

- **Năng lực phố nội bộ:** 900 xcqđ/h/làn cho phố nội bộ hai chiều không có thẻ `lanes`.
- **Số làn mặc định:** dùng khi OSM thiếu thẻ `lanes`.
  - motorway, trunk: 3 làn mỗi chiều;
  - primary, secondary: 2 làn mỗi chiều;
  - các cấp còn lại: 1 làn mỗi chiều.
- **Phạm vi mở rộng:** mỗi đoạn mở thêm tối đa 2 làn mỗi chiều. Chỉ mở rộng đường cấp motorway đến tertiary.
- **Chi phí mở rộng:**
  - xây dựng đường 6 triệu đ/m², hiệu chỉnh từ dự án Vành đai 1 Hoàng Cầu – Voi Phục;
  - cầu 183 tỷ/làn-km, hiệu chỉnh từ cầu Vĩnh Tuy giai đoạn 2;
  - GPMB = giá đất VT1 × 3,5 m × chiều dài, hệ số bồi thường 1.
- **Cầu Trần Hưng Đạo:** tổng mức đầu tư 15.967 tỷ, dài 4,18 km. Số làn (3 làn mỗi chiều) là giả định.
