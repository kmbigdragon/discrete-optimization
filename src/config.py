"""Tham số dùng chung cho toàn bộ project."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
FIG_DIR = ROOT / "figures"
OUT_DIR = ROOT / "results"

# Hệ tọa độ phẳng: UTM 48N (mét), dùng cho độ dài và hình học
CRS_UTM = "EPSG:32648"

# ---------------------------------------------------------------------------
# Vùng nghiên cứu = các phường thuộc Khu vực giá 1, 2, 3, 6 của bảng giá đất 2026
# (lõi nội đô, vành đai 2 - 3, và Long Biên ở bờ đông sông Hồng)
# ---------------------------------------------------------------------------
PRICE_ZONES = [1, 2, 3, 6]
# Lõi trung tâm = các phường Khu vực 1 trừ phường Tây Hồ (nằm ngoài vành đai 1)
CORE_EXCLUDE = ["Phường Tây Hồ"]
# Bờ đông sông Hồng = Khu vực 6 (Long Biên, Bồ Đề, Phúc Lợi, Việt Hưng)
EAST_BANK_ZONE = 6

# Bộ lọc OSM (Overpass) cho mạng lưới đường phố. Giữ cả đường cấm ô tô nhưng
# cho xe máy (vd. cầu Long Biên) vì lưu lượng tính theo xe con quy đổi (xcqđ).
OSM_FILTER = ('["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential)(_link)?$"]'
              '["area"!~"yes"]["motor_vehicle"!~"no"]["access"!~"^(private|no)$"]')

# ---------------------------------------------------------------------------
# Năng lực thông hành - TCVN 13592:2022, Bảng 4 (mục 6.4.1):
#   đường 2 làn 2 chiều không phân cách : 2800 xcqđ/h cho cả 2 làn
#   đường nhiều làn không phân cách     : 1600 xcqđ/h/làn
#   đường nhiều làn có phân cách        : 1800 xcqđ/h/làn
# ---------------------------------------------------------------------------
CAP_DIVIDED = 1800      # xcqđ/h/làn
CAP_UNDIVIDED = 1600    # xcqđ/h/làn
CAP_TWO_LANE = 1400     # = 2800 / 2, mỗi chiều
CAP_LOCAL = 900         # phố nội bộ/dân sinh hẹp (giả định: 1 làn hỗn hợp, nhiều xe máy, giao cắt dày)

# Loại đường OSM được giữ lại (mạng lưới đường phố, bỏ ngõ/ngách "service")
HIGHWAY_KEEP = ["motorway", "motorway_link", "trunk", "trunk_link",
                "primary", "primary_link", "secondary", "secondary_link",
                "tertiary", "tertiary_link", "unclassified", "residential"]

# Số làn mặc định MỖI CHIỀU khi OSM không có thẻ lanes
DEFAULT_LANES_PER_DIR = {
    "motorway": 3, "trunk": 3, "primary": 2, "secondary": 2, "tertiary": 1,
    "motorway_link": 1, "trunk_link": 1, "primary_link": 1,
    "secondary_link": 1, "tertiary_link": 1,
    "unclassified": 1, "residential": 1,
}

# ---------------------------------------------------------------------------
# Mô hình chi phí mở rộng (tỷ đồng)
# ---------------------------------------------------------------------------
LANE_WIDTH = 3.5                 # m, TCVN 13592:2022 Bảng 10 (phố chính thứ yếu)
MAX_ADD_LANES = 2                # tối đa thêm 2 làn mỗi chiều cho một đoạn đường
# Chỉ xét mở rộng trên mạng đường phố chính / gom (không mở rộng phố nội bộ, ngõ)
EXPANDABLE_HW = ["motorway", "trunk", "primary", "secondary", "tertiary"]
# Chi phí xây lắp đường đô thị (đồng/m²).
# Hiệu chỉnh từ dự án Vành đai 1, đoạn Hoàng Cầu - Voi Phục (GĐ1, phê duyệt 2018):
#   chi phí xây dựng 627 tỷ cho ~2,27 km x 50 m  =>  ~5,5 triệu đồng/m²,
#   cộng ~10% chi phí khác (tư vấn, QLDA, dự phòng)  =>  ~6 triệu đồng/m².
BUILD_COST_PER_M2 = 6e6
# Cầu, cầu cạn: chi phí theo làn-km (đồng), không có GPMB.
# Hiệu chỉnh từ cầu Vĩnh Tuy GĐ2: 2.538 tỷ / (3,473 km x 4 làn) ~ 183 tỷ/làn-km
BRIDGE_COST_PER_LANE_KM = 183e9
# Bồi thường GPMB = hệ số x giá đất VT1 (giá cụ thể khi bồi thường thường cao hơn bảng giá)
COMPENSATION_FACTOR = 1.0
# Phần diện tích phải thu hồi khi mở thêm 1 làn: làn xe + phần vỉa hè dịch chuyển
ACQUIRE_WIDTH_PER_LANE = LANE_WIDTH

# ---------------------------------------------------------------------------
# Cung ứng viên xây mới (năng lực hiện trạng = 0), theo đúng mô hình Fulkerson 1959.
# Cầu Trần Hưng Đạo: khởi công 9/10/2025, dự kiến xong 2027; tổng mức đầu tư ~15.967 tỷ,
# tuyến dài 4,18 km, từ ngã 5 Trần Hưng Đạo - Trần Thánh Tông tới phố Nguyễn Sơn (Long Biên).
# Số làn chưa công bố trong nguồn đã đọc -> giả định 3 làn/chiều (theo phương án tiền khả thi).
# ---------------------------------------------------------------------------
NEW_LINKS = [
    dict(name="Cầu Trần Hưng Đạo (dự án)", a=(21.01904, 105.85871), b=(21.04310, 105.88610),
         length=4180.0, lanes_per_dir=3, total_cost_bil=15967.0),
]

# Ngân sách tham chiếu (tỷ đồng) để đặt các mốc trên đường cong v(B)
REF_BUDGETS = {"Cầu Vĩnh Tuy GĐ2": 2538.0, "VĐ1 Hoàng Cầu - Voi Phục": 7211.0}

RANDOM_SEED = 2026
