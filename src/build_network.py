"""
Dựng mô hình mạng lưới giao thông nội thành Hà Nội từ OpenStreetMap (OSMnx, Boeing 2017)
và gán thông số cho từng cung (đoạn đường có hướng):

  * cap   : năng lực thông hành (xcqđ/h) theo TCVN 13592:2022, Bảng 4
  * dcap  : năng lực tăng thêm khi mở thêm 1 làn (xcqđ/h)
  * costA : chi phí mở 1 làn theo mô hình A - chỉ hạ tầng (làn-km)
  * costB : chi phí mở 1 làn theo mô hình B - xây lắp + GPMB (tỷ đồng)
  * price : giá đất ở VT1 (đồng/m²) theo bảng giá 2026 (NQ 52/2025/NQ-HĐND)

Kết quả lưu vào data/network.pkl (nodes, edges, wards dạng GeoDataFrame, hệ UTM 48N).

    python src/build_network.py
"""
import json
import pickle
import re
import unicodedata

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.ops import unary_union

from config import *

ox.settings.use_cache = True
ox.settings.cache_folder = str(DATA_DIR / "osm_cache")
ox.settings.requests_timeout = 600
ox.settings.log_console = False
ox.settings.useful_tags_way = sorted(set(ox.settings.useful_tags_way) |
                                     {"lanes:forward", "lanes:backward", "motorcar", "layer"})

BBOX = (105.74, 20.94, 105.97, 21.11)       # (west, south, east, north) bao toàn vùng

HW_RANK = ["motorway", "trunk", "primary", "secondary", "tertiary",
           "unclassified", "residential"]
MAJOR = {"motorway", "trunk", "primary", "secondary"}


# ----------------------------------------------------------------------------- utils
def first(v):
    return v[0] if isinstance(v, list) else v


def as_list(v):
    if isinstance(v, list):
        return v
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return []
    return [v]


def hw_class(v):
    """Loại đường 'cao nhất' của cung (sau khi OSMnx gộp nhiều way)."""
    best, link = None, False
    for h in as_list(v):
        h = str(h)
        link |= h.endswith("_link")
        base = h.replace("_link", "")
        if base in HW_RANK and (best is None or HW_RANK.index(base) < HW_RANK.index(best)):
            best = base
    return best or "residential", link


def min_number(v):
    """Số làn: lấy giá trị nhỏ nhất (đoạn hẹp nhất) trong các thẻ đã gộp."""
    nums = []
    for x in as_list(v):
        nums += [float(t) for t in re.findall(r"\d+(?:\.\d+)?", str(x))]
    return min(nums) if nums else np.nan


def truthy(v):
    return any(str(x).lower() not in ("no", "false", "nan", "none", "0") for x in as_list(v))


def norm_name(s):
    """Chuẩn hóa tên phố: bỏ tiền tố 'Phố/Đường', phần ngoặc và mô tả đoạn 'từ ... đến ...'."""
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return ""
    s = unicodedata.normalize("NFC", str(s)).lower().strip()
    s = s.replace("–", "-")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.split(r"\s(?:từ|đoạn|đến)\s", " " + s + " ")[0]
    s = re.sub(r"^\s*(phố|đường|đại lộ)\s+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def alley_parent(s):
    """'Ngõ 885 Đường Tam Trinh' -> 'tam trinh' (thửa đất mặt ngõ: dùng giá VT2 của phố chính)."""
    s = unicodedata.normalize("NFC", str(s)).lower().strip()
    m = re.match(r"^(?:ngõ|ngách|hẻm)\s+[\d/]+[a-z]?\s+(.*)$", s)
    return norm_name(m.group(1)) if m else ""


# ----------------------------------------------------------------------------- wards
def load_wards():
    zones = json.loads((DATA_DIR / "landprice_zones.json").read_text(encoding="utf-8"))
    name2zone = {unicodedata.normalize("NFC", w): int(k) for k, ws in zones.items() for w in ws}
    g = ox.features_from_bbox(BBOX, {"boundary": "administrative"}).reset_index()
    g = g[(g["element"] == "relation") & (g["admin_level"].astype(str) == "6")].copy()
    g["name"] = g["name"].map(lambda s: unicodedata.normalize("NFC", str(s)).replace("–", "-"))
    g = g[g["name"].isin(name2zone)][["id", "name", "geometry"]].copy()
    missing = set(name2zone) - set(g["name"])
    if missing:
        raise RuntimeError(f"Không tìm thấy ranh giới OSM của: {missing}")
    g["zone"] = g["name"].map(name2zone)
    g["core"] = (g["zone"] == 1) & ~g["name"].isin(CORE_EXCLUDE)
    g = gpd.GeoDataFrame(g, geometry="geometry", crs="EPSG:4326").to_crs(CRS_UTM)
    g["area_km2"] = g.area / 1e6
    return g.reset_index(drop=True)


# ----------------------------------------------------------------------------- land price
def load_prices():
    df = pd.read_csv(DATA_DIR / "landprice_hn2026.csv")
    df = df[df["land_type"] == "Đất ở"].copy()
    df["key"] = df["street"].map(norm_name)
    P = dict(
        vt1_zone=df.groupby(["zone", "key"])["vt1"].median().to_dict(),
        vt1_any=df.groupby("key")["vt1"].median().to_dict(),
        vt2_zone=df.groupby(["zone", "key"])["vt2"].median().to_dict(),
        vt2_any=df.groupby("key")["vt2"].median().to_dict(),
        zone_vt1=df.groupby("zone")["vt1"].median().to_dict(),
        zone_vt2=df.groupby("zone")["vt2"].median().to_dict(),
    )
    return P


def lookup_price(name, zone, P):
    """Giá đất ở (đồng/m²) cho một đoạn đường và nguồn của giá đó."""
    k = norm_name(name)
    if k and (zone, k) in P["vt1_zone"]:
        return P["vt1_zone"][(zone, k)], "street"
    if k and k in P["vt1_any"]:
        return P["vt1_any"][k], "street"
    a = alley_parent(name) if name else ""
    if a and (zone, a) in P["vt2_zone"] and P["vt2_zone"][(zone, a)] == P["vt2_zone"][(zone, a)]:
        return P["vt2_zone"][(zone, a)], "alley_vt2"
    if a and a in P["vt2_any"] and P["vt2_any"][a] == P["vt2_any"][a]:
        return P["vt2_any"][a], "alley_vt2"
    if k and not a:
        return P["zone_vt1"][zone], "zone_vt1"
    return P["zone_vt2"][zone], "zone_vt2"


def add_prices_costs(edges):
    P = load_prices()
    res = [lookup_price(nm, z, P) for nm, z in zip(edges["name1"], edges["zone"])]
    edges["price"] = [r[0] for r in res]
    edges["price_src"] = [r[1] for r in res]
    L = edges["length"].values
    struct = edges["structure"].values.astype(bool)
    edges["costA"] = L / 1000.0                                    # làn-km
    road_build = L * ACQUIRE_WIDTH_PER_LANE * BUILD_COST_PER_M2
    road_gpmb = L * ACQUIRE_WIDTH_PER_LANE * COMPENSATION_FACTOR * edges["price"].values
    bridge_cost = L / 1000.0 * BRIDGE_COST_PER_LANE_KM
    edges["costB_build"] = np.where(struct, bridge_cost, road_build) / 1e9   # tỷ đồng
    edges["costB_gpmb"] = np.where(struct, 0.0, road_gpmb) / 1e9
    edges["costB"] = edges["costB_build"] + edges["costB_gpmb"]
    return edges


def summary(nodes, edges):
    print("\n=== TÓM TẮT MẠNG LƯỚI ===")
    print(f"nút: {len(nodes)}, cung: {len(edges)}, tổng chiều dài (một chiều): "
          f"{edges["length"].sum() / 1000:.0f} km")
    print(edges.groupby("hw").agg(n=("cap", "size"), km=("length", lambda s: s.sum() / 1000),
                                  cap_mean=("cap", "mean")).round(1).to_string())
    w = edges.groupby("price_src")["length"].sum()
    print("nguồn giá đất (theo chiều dài):", (w / w.sum()).round(3).to_dict())
    named = edges.name1 != ""
    print("đoạn có tên khớp bảng giá (phố hoặc ngõ của phố): "
          f"{edges.loc[named & edges.price_src.isin(['street', 'alley_vt2']), 'length'].sum() / edges.loc[named, 'length'].sum():.1%}")
    print(f"cầu/hầm/cầu cạn: {int(edges.structure.sum())} cung")


# ----------------------------------------------------------------------------- capacity
def capacity(row):
    """Trả về (số làn theo chiều này, năng lực/làn, năng lực cung, năng lực/làn khi mở rộng)."""
    hw = row["hw"]
    oneway = truthy(row.get("oneway"))
    lanes_tot = min_number(row.get("lanes"))
    rev = row.get("reversed")
    rev = rev if isinstance(rev, (bool, np.bool_)) else None
    fwd = min_number(row.get("lanes:forward"))
    bwd = min_number(row.get("lanes:backward"))

    if oneway:
        n = lanes_tot if lanes_tot == lanes_tot else DEFAULT_LANES_PER_DIR[hw]
        per_lane = CAP_DIVIDED if hw in MAJOR or n >= 2 else CAP_UNDIVIDED
        n_total_equiv = 2 * n
    else:
        if rev is not None and (fwd == fwd or bwd == bwd):
            n = (bwd if rev else fwd)
            if n != n:
                n = max(1.0, np.floor(lanes_tot / 2)) if lanes_tot == lanes_tot else DEFAULT_LANES_PER_DIR[hw]
        elif lanes_tot == lanes_tot:
            n = max(1.0, np.floor(lanes_tot / 2))
        else:
            n = DEFAULT_LANES_PER_DIR[hw]
        n_total_equiv = lanes_tot if lanes_tot == lanes_tot else 2 * n
        if n_total_equiv >= 4:
            per_lane = CAP_UNDIVIDED
        else:
            per_lane = CAP_TWO_LANE
    n = max(1.0, float(n))
    if hw == "residential" and not oneway and not (lanes_tot == lanes_tot):
        cap = CAP_LOCAL * n                                   # phố nội bộ hẹp
    else:
        cap = per_lane * n
    dcap = CAP_DIVIDED if (oneway and hw in MAJOR) else CAP_UNDIVIDED
    return n, per_lane, cap, dcap


# ----------------------------------------------------------------------------- main
def build():
    DATA_DIR.mkdir(exist_ok=True)
    print("1) Ranh giới 32 phường (OSM, admin_level=6) ...")
    wards = load_wards()
    print(f"   {len(wards)} phường, tổng diện tích {wards.area_km2.sum():.1f} km²; "
          f"lõi: {wards.core.sum()} phường")
    study = unary_union(wards.geometry).buffer(25)
    study_ll = gpd.GeoSeries([study], crs=CRS_UTM).to_crs("EPSG:4326").iloc[0]

    print("2) Tải mạng lưới đường từ OSM (OSMnx) ...")
    G = ox.graph_from_polygon(study_ll, custom_filter=OSM_FILTER, simplify=True,
                              retain_all=False, truncate_by_edge=True)
    print(f"   thô: {G.number_of_nodes()} nút, {G.number_of_edges()} cung")
    G = ox.project_graph(G, to_crs=CRS_UTM)
    print("3) Gộp các nút giao phức hợp (tolerance 12 m) ...")
    G = ox.consolidate_intersections(G, tolerance=12, rebuild_graph=True,
                                     dead_ends=True, reconnect_edges=True)
    G.remove_edges_from(list(nx.selfloop_edges(G)))
    # giữ thành phần liên thông mạnh lớn nhất: mọi cặp nút đều có đường đi hai chiều
    big = max(nx.strongly_connected_components(G), key=len)
    G = G.subgraph(big).copy()
    G = nx.convert_node_labels_to_integers(G, ordering="default")
    print(f"   sau xử lý: {G.number_of_nodes()} nút, {G.number_of_edges()} cung")

    nodes, edges = ox.graph_to_gdfs(G)
    edges = edges.reset_index()

    print("4) Năng lực thông hành theo TCVN 13592:2022 ...")
    hw = edges["highway"].map(hw_class)
    edges["hw"] = [h for h, _ in hw]
    edges["is_link"] = [l for _, l in hw]
    caps = edges.apply(capacity, axis=1, result_type="expand")
    edges[["lanes_dir", "cap_lane", "cap", "dcap"]] = caps
    edges["structure"] = edges.get("bridge", pd.Series(index=edges.index)).map(truthy) | \
        edges.get("tunnel", pd.Series(index=edges.index)).map(truthy)
    edges["name1"] = edges["name"].map(lambda v: first(v) if v == v else "") if "name" in edges else ""
    edges["name1"] = edges["name1"].fillna("").astype(str)

    print("5) Gán phường / khu vực giá, giá đất VT1 (NQ 52/2025) ...")
    mid = gpd.GeoDataFrame(geometry=edges.geometry.interpolate(0.5, normalized=True), crs=CRS_UTM)
    j = gpd.sjoin_nearest(mid, wards[["name", "zone", "core", "geometry"]], how="left")
    j = j[~j.index.duplicated()]
    edges["ward"] = j["name"].values
    edges["zone"] = j["zone"].values
    nj = gpd.sjoin_nearest(nodes[["geometry"]], wards[["name", "zone", "core", "geometry"]], how="left")
    nj = nj[~nj.index.duplicated()]
    nodes["ward"] = nj["name"].values
    nodes["zone"] = nj["zone"].values
    nodes["core"] = nj["core"].values.astype(bool)
    nodes["inside"] = nodes.geometry.within(unary_union(wards.geometry).buffer(1))

    print("6) Chi phí mở rộng 1 làn (mô hình A: làn-km; mô hình B: tỷ đồng) ...")
    edges = add_prices_costs(edges)

    keep_e = ["u", "v", "key", "osmid", "hw", "is_link", "name1", "oneway", "lanes_dir",
              "cap_lane", "cap", "dcap", "length", "structure", "ward", "zone", "price",
              "price_src", "costA", "costB", "costB_build", "costB_gpmb", "geometry"]
    edges = gpd.GeoDataFrame(edges[keep_e], geometry="geometry", crs=CRS_UTM)
    ll = nodes.geometry.to_crs("EPSG:4326")
    nodes["lon"], nodes["lat"] = ll.x.values, ll.y.values
    nodes = nodes[["x", "y", "lon", "lat", "ward", "zone", "core", "inside", "geometry"]]
    with open(DATA_DIR / "network.pkl", "wb") as f:
        pickle.dump(dict(nodes=nodes, edges=edges, wards=wards), f)

    summary(nodes, edges)


def costs_only():
    """Chỉ tính lại giá đất và chi phí trên mạng lưới đã lưu (không tải lại OSM)."""
    with open(DATA_DIR / "network.pkl", "rb") as f:
        d = pickle.load(f)
    d["edges"] = add_prices_costs(d["edges"])
    with open(DATA_DIR / "network.pkl", "wb") as f:
        pickle.dump(d, f)
    summary(d["nodes"], d["edges"])


if __name__ == "__main__":
    import sys
    costs_only() if "--costs-only" in sys.argv else build()
