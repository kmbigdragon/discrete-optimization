"""
Vẽ toàn bộ hình cho slide từ data/network.pkl và results/ (chạy sau run_analysis.py).

    python src/figures.py
"""
import json
import pickle

import geopandas as gpd
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import osmnx as ox
import pandas as pd
from matplotlib.collections import LineCollection
from matplotlib.colors import LinearSegmentedColormap, LogNorm, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
from shapely.ops import unary_union

from config import *
from flowtools import Net

FIG_DIR.mkdir(exist_ok=True)

# ----------------------------------------------------------------------------- phong cách
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
ROAD = "#c9c9c9"
WATER = "#d6e4f0"
EMPH = "#a01e1e"            # đỏ đậm của theme slide: nút thắt / lát cắt
C1, C2 = "#257de0", "#f47230"                    # slot 1-2 bảng màu phân loại
BLUES = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
CMAP_BLUE = LinearSegmentedColormap.from_list("blues", BLUES)
CMAP_ORANGE = mpl.colormaps["Oranges"]
CMAP_RED = LinearSegmentedColormap.from_list("reds", ["#f6d2d2", "#e08a8a", "#c04848", EMPH, "#5c0a0a"])

fonts = {f.name for f in mpl.font_manager.fontManager.ttflist}
mpl.rcParams.update({
    "font.family": "Segoe UI" if "Segoe UI" in fonts else "DejaVu Sans",
    "font.size": 11, "axes.titlesize": 12, "axes.labelsize": 11,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.grid": False, "grid.color": GRID, "grid.linestyle": "-", "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "savefig.dpi": 220, "savefig.bbox": "tight", "figure.dpi": 100,
})


def vn(x, nd=0):
    """Định dạng số kiểu Việt Nam: 92.700 ; 3,6"""
    s = f"{x:,.{nd}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


VNF = FuncFormatter(lambda x, _: vn(x, 0) if abs(x - round(x)) < 1e-9 else vn(x, 2).rstrip("0").rstrip(","))

net = Net()
E, ND, W = net.edges, net.nodes, net.wards
NET2 = Net().add_candidates()          # có thêm cung ứng viên (cầu mới) ở cuối danh sách
E2 = NET2.edges
R = json.loads((OUT_DIR / "results.json").read_text(encoding="utf-8"))
with open(OUT_DIR / "edge_results.pkl", "rb") as f:
    X = pickle.load(f)


def water():
    p = DATA_DIR / "water.pkl"
    if p.exists():
        return pickle.loads(p.read_bytes())
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(DATA_DIR / "osm_cache")
    poly = gpd.GeoSeries([unary_union(W.geometry).buffer(1500)], crs=CRS_UTM).to_crs("EPSG:4326").iloc[0]
    g = ox.features_from_polygon(poly, {"natural": "water", "waterway": "riverbank", "water": "river"})
    g = g[g.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(CRS_UTM)
    g = g[g.area > 2e4][["geometry"]].reset_index(drop=True)
    p.write_bytes(pickle.dumps(g))
    return g


WATER_G = water()
XMIN, YMIN, XMAX, YMAX = W.total_bounds


def lines(geoms):
    return [np.asarray(g.coords) for g in geoms]


SEGS = lines(E.geometry)
SEGS2 = lines(E2.geometry)
CORE = unary_union(W.loc[W.core].geometry)


def short(nm, maxlen=27):
    for p in ["Đường ", "Phố "]:
        if nm.startswith(p):
            nm = nm[len(p):]
    nm = nm.replace("Nguyễn Chí Thanh", "N.C.Thanh").replace("Trần Duy Hưng", "T.D.Hưng")
    nm = nm or "(đường không tên)"
    return nm if len(nm) <= maxlen else nm[:maxlen - 1] + "…"


def base(ax, roads=True, wards=True, core=True, extent=None, road_alpha=1.0):
    WATER_G.plot(ax=ax, color=WATER, linewidth=0, zorder=0)
    if roads:
        w = E["hw"].map({"motorway": 1.0, "trunk": 1.0, "primary": 0.8, "secondary": 0.6,
                         "tertiary": 0.45, "unclassified": 0.3, "residential": 0.25}).values
        ax.add_collection(LineCollection(SEGS, colors=ROAD, linewidths=w, alpha=road_alpha, zorder=1))
    if wards:
        W.boundary.plot(ax=ax, color="#9a9a9a", linewidth=0.5, zorder=2)
    if core:
        gpd.GeoSeries([CORE], crs=CRS_UTM).boundary.plot(ax=ax, color=INK, linewidth=1.3, zorder=6)
    x0, y0, x1, y1 = extent if extent else (XMIN, YMIN, XMAX, YMAX)
    ax.set_xlim(x0 - 200, x1 + 200)
    ax.set_ylim(y0 - 200, y1 + 200)
    ax.set_aspect("equal")
    ax.set_axis_off()


def scalebar(ax, km=2, loc=(0.04, 0.04)):
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    x = x0 + loc[0] * (x1 - x0)
    y = y0 + loc[1] * (y1 - y0)
    ax.plot([x, x + km * 1000], [y, y], color=INK, lw=2, solid_capstyle="butt", zorder=10)
    ax.text(x + km * 500, y + 0.012 * (y1 - y0), f"{km} km", ha="center", va="bottom", fontsize=9, color=INK)


def edge_collection(idx, values=None, cmap=None, norm=None, color=None, widths=1.5, z=5, segs=None):
    segs = segs if segs is not None else SEGS
    lc = LineCollection([segs[i] for i in idx], linewidths=widths, zorder=z, capstyle="round")
    if values is not None:
        lc.set_array(np.asarray(values))
        lc.set_cmap(cmap)
        lc.set_norm(norm)
    else:
        lc.set_color(color)
    return lc


def legend_below(fig, handles, ncol=2, y=0.0):
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, y), ncol=ncol, fontsize=9.5)


def number_labels(ax, idx, value, edges=E, max_n=12, color=EMPH, min_gap=380):
    """Đánh số các phố (gộp theo tên) tại đoạn có giá trị lớn nhất; nhãn gần nhau được đẩy ra
    và nối bằng đường dẫn. Trả về danh sách (số, tên, tổng)."""
    d = pd.DataFrame(dict(i=idx, name=edges.name1.values[idx], val=value))
    d["name"] = d["name"].replace("", "(đường không tên)")
    g = d.groupby("name").agg(val=("val", "sum"), i=("i", lambda s: s.iloc[np.argmax(d.loc[s.index, "val"].values)]))
    g = g.sort_values("val", ascending=False).head(max_n)
    placed, out = [], []
    cand = [(0, 0)] + [(r * np.cos(a), r * np.sin(a)) for r in (450, 800, 1150)
                       for a in np.radians(np.arange(0, 360, 45))]
    for k, (nm, r) in enumerate(g.iterrows(), 1):
        p = edges.geometry.iloc[int(r["i"])].interpolate(0.5, normalized=True)
        for dx, dy in cand:
            q = (p.x + dx, p.y + dy)
            if all(np.hypot(q[0] - a, q[1] - b) >= min_gap for a, b in placed):
                break
        placed.append(q)
        if q != (p.x, p.y):
            ax.plot([p.x, q[0]], [p.y, q[1]], color=INK2, lw=0.6, zorder=12)
        ax.scatter([q[0]], [q[1]], s=150, color="white", edgecolor=color, linewidth=1.2, zorder=13)
        ax.text(q[0], q[1], str(k), ha="center", va="center", fontsize=7.5, color=INK, zorder=14, fontweight="bold")
        out.append((k, nm, r["val"]))
    return out


def list_panel(ax, items, title, unit="", extra=None):
    ax.set_axis_off()
    ax.text(0, 1.0, title, fontsize=10.5, color=INK, va="top", fontweight="bold", transform=ax.transAxes)
    step = min(0.058, 0.92 / (len(items) + 2))
    for j, (k, nm, val) in enumerate(items):
        y = 0.94 - j * step
        ax.scatter([0.03], [y], s=130, color="white", edgecolor=EMPH, linewidth=1.2, transform=ax.transAxes, clip_on=False)
        ax.text(0.03, y, str(k), ha="center", va="center", fontsize=7, color=INK, fontweight="bold", transform=ax.transAxes)
        ax.text(0.10, y, short(nm), fontsize=9, color=INK, va="center", transform=ax.transAxes)
        ax.text(1.0, y, vn(val) + unit, fontsize=9, color=INK2, va="center", ha="right", transform=ax.transAxes)
    if extra:
        y = 0.94 - len(items) * step
        ax.text(0.10, y, extra[0], fontsize=9, color=INK2, va="center", transform=ax.transAxes)
        ax.text(1.0, y, extra[1], fontsize=9, color=INK2, va="center", ha="right", transform=ax.transAxes)


def save(fig, name):
    fig.savefig(FIG_DIR / name, facecolor="white")
    plt.close(fig)
    print("  ->", FIG_DIR / name)


# ============================================================================ F01 vùng nghiên cứu
def fig_study_area():
    fig, ax = plt.subplots(figsize=(9.5, 8.4))
    pz = R["network"]["price_median_by_zone"]
    zone_col = {1: "#d94801", 2: "#fd8d3c", 3: "#fdbe85", 6: "#feedde"}
    W.plot(ax=ax, color=[zone_col[z] for z in W.zone], alpha=0.55, linewidth=0, zorder=0)
    base(ax, wards=True, core=True)
    src = X["S1_src"]
    ax.scatter(ND.x.values[src], ND.y.values[src], s=9, color=INK, zorder=8, linewidths=0)
    for _, r in W.iterrows():
        c = r.geometry.representative_point()
        ax.text(c.x, c.y, r["name"].replace("Phường ", ""), fontsize=6.5, ha="center", va="center",
                color=INK, zorder=9)
    hnd = [Patch(color=zone_col[z], alpha=0.7, label=f"Khu vực giá {z}: trung vị VT1 {vn(pz[str(z)] / 1e6)} tr.đ/m²")
           for z in [1, 2, 3, 6]]
    hnd += [Line2D([], [], color=INK, lw=1.3, label="Lõi trung tâm (8 phường)"),
            Line2D([], [], color="none", marker="o", markerfacecolor=INK, markersize=4,
                   label=f"Cửa ngõ biên vùng ({len(src)} nút)")]
    scalebar(ax)
    legend_below(fig, hnd, ncol=2, y=0.04)
    save(fig, "F01_study_area.png")


# ============================================================================ F02 năng lực & giá đất
def fig_capacity_price():
    fig, axs = plt.subplots(1, 2, figsize=(13, 6.2))
    ax = axs[0]
    base(ax, roads=False, core=True)
    ax.add_collection(LineCollection(SEGS, colors=ROAD, linewidths=0.25, zorder=1))
    art = np.where(~E.hw.isin(["residential", "unclassified"]).values)[0]
    norm = Normalize(0, 7200)
    lc = edge_collection(art, E.cap.values[art], CMAP_BLUE, norm, widths=0.4 + E.cap.values[art] / 3000)
    ax.add_collection(lc)
    cb = fig.colorbar(lc, ax=ax, shrink=0.6, pad=0.01, format=VNF)
    cb.set_label("Năng lực một chiều (xcqđ/h)")
    cb.outline.set_visible(False)
    ax.set_title("(a) Năng lực thông hành theo TCVN 13592:2022", loc="left", color=INK)
    scalebar(ax)
    ax = axs[1]
    base(ax, roads=False, core=True)
    norm = LogNorm(20, 700)
    nb = np.where(~E.structure.values)[0]
    lc = edge_collection(nb, E.price.values[nb] / 1e6, CMAP_ORANGE, norm, widths=0.5)
    ax.add_collection(lc)
    st = np.where(E.structure.values)[0]
    ax.add_collection(edge_collection(st, color=INK2, widths=1.0))
    cb = fig.colorbar(lc, ax=ax, shrink=0.6, pad=0.01)
    cb.ax.yaxis.set_major_locator(FixedLocator([20, 50, 100, 200, 500]))
    cb.ax.yaxis.set_minor_locator(NullLocator())
    cb.ax.yaxis.set_major_formatter(VNF)
    cb.set_label("Giá đất ở VT1 (triệu đồng/m², thang log)")
    cb.outline.set_visible(False)
    ax.set_title("(b) Giá đất 2026 (NQ 52/2025/NQ-HĐND) gán cho từng đoạn", loc="left", color=INK)
    ax.legend(handles=[Line2D([], [], color=INK2, lw=1, label="cầu / cầu cạn / hầm (không GPMB)")],
              loc="lower right", fontsize=8.5)
    fig.tight_layout()
    save(fig, "F02_capacity_price.png")


# ============================================================================ F03 S1
def fig_s1():
    fig = plt.figure(figsize=(13, 8.4))
    gs = fig.add_gridspec(1, 2, width_ratios=[3, 1.05], wspace=0.02)
    ax = fig.add_subplot(gs[0])
    base(ax, road_alpha=0.8)
    fl = X["S1_flow"]
    idx = np.where(fl > 1)[0]
    ax.add_collection(edge_collection(idx, color=C1, widths=0.3 + 2.2 * fl[idx] / fl.max(), z=4))
    ce = X["S1_cut"]
    ax.add_collection(edge_collection(ce, color=EMPH, widths=4.0, z=7))
    src = X["S1_src"]
    ax.scatter(ND.x.values[src], ND.y.values[src], s=8, color=INK, zorder=8, linewidths=0)
    items = number_labels(ax, ce, net.cap[ce].astype(float), max_n=22)
    scalebar(ax)
    v = R["scenarios"]["S1"]["maxflow"]
    hnd = [Line2D([], [], color=C1, lw=2, label="Luồng cực đại (độ dày ~ lưu lượng)"),
           Line2D([], [], color=EMPH, lw=4, label=f"Lát cắt cực tiểu: {len(ce)} đoạn, {vn(v)} xcqđ/h"),
           Line2D([], [], color=INK, lw=1.3, label="Lõi trung tâm (đích)"),
           Line2D([], [], color="none", marker="o", markerfacecolor=INK, markersize=4, label="Cửa ngõ (nguồn)")]
    legend_below(fig, hnd, ncol=2, y=0.06)
    axl = fig.add_subplot(gs[1])
    rest = net.cap[ce].sum() - sum(i[2] for i in items)
    list_panel(axl, items, "Phố trong lát cắt (xcqđ/h)",
               extra=("các đoạn khác", vn(rest)) if rest > 0 else ("tổng", vn(net.cap[ce].sum())))
    save(fig, "F03_S1_mincut.png")


# ============================================================================ F04 S2
def fig_s2():
    ce = X["S2_cut"]
    g = unary_union(E.geometry.iloc[ce]).bounds
    ext = (g[0] - 2500, g[1] - 1200, g[2] + 2500, g[3] + 1200)
    fig, ax = plt.subplots(figsize=(9.5, 7.6))
    east = W.zone == EAST_BANK_ZONE
    W.loc[east].plot(ax=ax, color="#feedde", linewidth=0, zorder=0)
    base(ax, extent=ext, road_alpha=0.9)
    ax.add_collection(edge_collection(ce, color=EMPH, widths=4.5, z=7))
    tab = pd.DataFrame(R["scenarios"]["S2"]["cut_by_street"])
    offs = {"Cầu Long Biên": (-2300, 900), "Cầu Chương Dương": (-2600, -1000),
            "Cầu Vĩnh Tuy": (-3300, -600), "Cầu Vĩnh Tuy (Làn xe máy)": (1400, -1300),
            "Cầu Thanh Trì": (-3200, -900), "Đường xe máy Cầu Thanh Trì": (900, -1200)}
    done = set()
    for i in ce:
        nm = E.name1.iloc[i]
        if nm in done:
            continue
        done.add(nm)
        capv = tab.loc[tab.street == nm, "cap"].sum()
        p = E.geometry.iloc[i].interpolate(0.5, normalized=True)
        dx, dy = offs.get(nm, (600, 600))
        ax.annotate(f"{nm}\n{vn(capv)} xcqđ/h", (p.x, p.y), (p.x + dx, p.y + dy),
                    fontsize=8.5, color=INK, zorder=12, ha="center",
                    arrowprops=dict(arrowstyle="-", color=INK2, lw=0.6),
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.9))
    v = R["scenarios"]["S2"]["maxflow"]
    hnd = [Patch(color="#feedde", label="Bờ đông: Long Biên, Bồ Đề, Việt Hưng, Phúc Lợi (nguồn)"),
           Line2D([], [], color=EMPH, lw=4.5, label=f"Lát cắt cực tiểu = các cầu: {vn(v)} xcqđ/h"),
           Line2D([], [], color=INK, lw=1.3, label="Lõi trung tâm")]
    scalebar(ax, km=1)
    legend_below(fig, hnd, ncol=2, y=0.06)
    save(fig, "F04_S2_bridges.png")


# ============================================================================ F05 phường
def fig_wards():
    wd = pd.DataFrame(R["wards"])
    fig, axs = plt.subplots(1, 2, figsize=(13, 6.2))
    ax = axs[0]
    g = W.merge(wd[["ward", "maxflow"]], left_on="name", right_on="ward", how="left")
    norm = Normalize(0, wd.maxflow.max())
    g[~g.core].plot(ax=ax, column="maxflow", cmap=CMAP_BLUE, norm=norm, linewidth=0, zorder=0)
    g[g.core].plot(ax=ax, color="#efefef", linewidth=0, zorder=0)
    base(ax, roads=True, road_alpha=0.35)
    for _, r in g[~g.core].iterrows():
        c = r.geometry.representative_point()
        ax.text(c.x, c.y, vn(r["maxflow"] / 1000), fontsize=8, ha="center", va="center",
                color="white" if r["maxflow"] > 0.55 * wd.maxflow.max() else INK, zorder=9)
    sm = mpl.cm.ScalarMappable(norm=norm, cmap=CMAP_BLUE)
    cb = fig.colorbar(sm, ax=ax, shrink=0.6, pad=0.01, format=VNF)
    cb.set_label("Luồng cực đại phường → lõi (xcqđ/h)")
    cb.outline.set_visible(False)
    ax.set_title("(a) Năng lực tiếp cận lõi của từng phường (nghìn xcqđ/h)", loc="left", color=INK)
    scalebar(ax)
    ax = axs[1]
    base(ax, road_alpha=0.8)
    fr = X["cut_freq"]
    idx = np.where(fr > 0)[0]
    idx = idx[np.argsort(fr[idx])]
    norm = Normalize(1, fr.max())
    lc = edge_collection(idx, fr[idx], CMAP_RED, norm, widths=1.2 + 3.0 * fr[idx] / fr.max(), z=6)
    ax.add_collection(lc)
    cb = fig.colorbar(lc, ax=ax, shrink=0.6, pad=0.01, ticks=np.arange(1, fr.max() + 1))
    cb.set_label(f"Số phường (trên {len(wd)}) có đoạn này trong lát cắt")
    cb.outline.set_visible(False)
    # nhãn gộp: các cầu xuất hiện trong nhiều lát cắt nhất (gộp theo tần suất)
    groups = {}
    for i in idx[::-1]:
        if not E.structure.iloc[i] or fr[i] < 3:
            continue
        nm = E.name1.iloc[i].replace(" (Làn xe máy)", "")
        f = int(fr[i])
        groups.setdefault(f, {}).setdefault(nm, i)
    spots = [(0.50, 0.90), (0.60, 0.16), (0.30, 0.95)]
    for (f, d), xy in zip(sorted(groups.items(), reverse=True), spots):
        txt = ", ".join(short(n) for n in d) + f"\n({f}/{len(wd)} phường)"
        for k, (nm, i) in enumerate(d.items()):
            p = E.geometry.iloc[i].interpolate(0.5, normalized=True)
            ax.annotate(txt if k == 0 else "", (p.x, p.y), xy, textcoords="axes fraction",
                        fontsize=8.5, color=INK, zorder=12, ha="left",
                        arrowprops=dict(arrowstyle="-", color=INK2, lw=0.6),
                        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.9) if k == 0 else None)
    ax.set_title("(b) Tần suất là nút thắt (24 bài toán phường → lõi)", loc="left", color=INK)
    fig.tight_layout()
    save(fig, "F05_wards.png")


# ============================================================================ F06 thuật toán
def fig_bench():
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.3), sharex=True)
    for ax, sc in zip(axs, ["S1", "S2"]):
        b = pd.DataFrame(R["bench"][sc])
        b["lab"] = b["algo"] + " · " + b["impl"]
        b = b.sort_values("seconds")
        y = np.arange(len(b))
        ax.barh(y, b.seconds, color=C1, height=0.6)
        ax.set_yticks(y, b.lab, fontsize=9.5)
        ax.set_xscale("log")
        ax.xaxis.set_major_formatter(VNF)
        ax.grid(axis="x")
        ax.set_axisbelow(True)
        for yi, s in zip(y, b.seconds):
            ax.text(s * 1.15, yi, (vn(s, 3) if s < 1 else vn(s, 2)) + " s", va="center", fontsize=9, color=INK)
        v = R["scenarios"][sc]["maxflow"]
        ax.set_title(f"{sc}: mọi thuật toán cho cùng v = {vn(v)} xcqđ/h", loc="left", color=INK)
        ax.set_xlabel("Thời gian chạy (giây, thang log)")
        ax.tick_params(axis="y", length=0)
        ax.spines["left"].set_visible(False)
    axs[0].set_xlim(left=2e-3, right=max(pd.DataFrame(R["bench"]["S1"]).seconds) * 8)
    fig.tight_layout()
    save(fig, "F06_bench.png")


# ============================================================================ F07 đường cong Fulkerson
def fig_curves():
    fig, axs = plt.subplots(2, 2, figsize=(12, 7.2), gridspec_kw=dict(height_ratios=[1.6, 1]))
    for j, sc in enumerate(["S1", "S2"]):
        ex = R["expansion"][sc]
        cv = np.array(ex["curveB"])
        ax = axs[0, j]
        Bmax = 15000 if sc == "S1" else cv[-1, 0] * 1.05
        ax.plot(cv[:, 0], cv[:, 1] / 1000, color=C1, lw=2)
        ax.set_xlim(0, Bmax)
        ax.set_ylim(ex["v0"] / 1000 * 0.95, None)
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        ax.set_ylabel("Luồng cực đại v(B), nghìn xcqđ/h")
        refs = REF_BUDGETS if sc == "S1" else {k: v for k, v in REF_BUDGETS.items() if "Vĩnh Tuy" in k}
        for nm, B in refs.items():
            vb = np.interp(B, cv[:, 0], cv[:, 1]) / 1000
            ax.axvline(B, color=AXIS, lw=0.8, zorder=0)
            ax.plot([B], [vb], "o", color=C1, ms=6, mec="white", mew=1.5)
            ax.annotate(f"{nm}\n{vn(B)} tỷ → +{vn(100 * (vb * 1000 / ex['v0'] - 1))}%",
                        (B, vb), (B + 0.03 * Bmax, vb - 0.10 * (ax.get_ylim()[1] - ax.get_ylim()[0])),
                        fontsize=8.5, color=INK)
        if sc == "S2" and ex.get("new_link_first_budget"):
            slope = np.diff(cv[:, 0]) / np.maximum(np.diff(cv[:, 1]), 1e-9)
            k = np.where(slope > 1.0)[0]
            if len(k):
                ax.plot(cv[k[0]:k[-1] + 2, 0], cv[k[0]:k[-1] + 2, 1] / 1000, color=C2, lw=2.5)
                xm = 0.5 * (cv[k[0], 0] + cv[k[-1] + 1, 0])
                ym = np.interp(xm, cv[:, 0], cv[:, 1]) / 1000
                ax.annotate("xây cầu Trần Hưng Đạo\n(sau khi đã mở rộng hết\ncác cầu hiện có)",
                            (xm, ym), (xm, ym - 9), ha="center", fontsize=8.5, color=INK,
                            arrowprops=dict(arrowstyle="-", color=INK2, lw=0.6))
        ttl = "S1 (cửa ngõ → lõi)" if sc == "S1" else "S2 (qua sông Hồng)"
        ax.set_title(f"{ttl}: v₀ = {vn(ex['v0'])} xcqđ/h", loc="left", color=INK)
        ax.xaxis.set_major_formatter(VNF)
        ax = axs[1, j]
        dB = np.diff(cv[:, 0])
        dv = np.diff(cv[:, 1])
        ok = dv > 1e-6
        mc = dB[ok] / dv[ok] * 1000          # tỷ đồng cho mỗi 1000 xcqđ/h
        Bs = cv[1:, 0][ok]
        ax.step(np.concatenate([[0], Bs]), np.concatenate([mc[:1], mc]), where="pre", color=C1, lw=1.6)
        ax.set_xlim(0, Bmax)
        ax.set_ylim(0, None)
        ax.grid(axis="y")
        ax.set_axisbelow(True)
        ax.xaxis.set_major_formatter(VNF)
        ax.yaxis.set_major_formatter(VNF)
        ax.set_xlabel("Ngân sách B (tỷ đồng)")
        ax.set_ylabel("Chi phí biên\n(tỷ đồng / 1.000 xcqđ/h)")
    fig.tight_layout()
    save(fig, "F07_fulkerson_curves.png")


# ============================================================================ F08 kế hoạch MILP S1
def plan_map(ax, lanes, title, ext=None, color=EMPH):
    base(ax, extent=ext, road_alpha=0.8)
    idx = np.where(lanes > 0)[0]
    ax.add_collection(edge_collection(idx, color=color, widths=1.8 + 1.6 * lanes[idx], z=7, segs=SEGS2))
    ax.set_title(title, loc="left", color=INK, fontsize=11)


def fig_milp():
    runs = [m for m in R["milp"] if m["scenario"] == "S1"]
    if not runs:
        print("  (chưa có kết quả MILP)")
        return
    fig, axs = plt.subplots(1, len(runs), figsize=(6.6 * len(runs), 6.6))
    axs = np.atleast_1d(axs)
    for ax, m in zip(axs, runs):
        lanes = X[f"S1_milp_{m['B']}"]
        t = (f"B = {vn(m['B'])} tỷ: +{vn(m['v'] - m['v0'])} xcqđ/h (+{vn(100 * (m['v'] / m['v0'] - 1))}%)\n"
             f"{m['n_edges']} đoạn, {vn(m['lane_km'], 1)} làn-km, GPMB {vn(100 * m['gpmb_bil'] / m['cost_bil'])}% chi phí")
        plan_map(ax, lanes, t)
        scalebar(ax)
    hnd = [Line2D([], [], color=EMPH, lw=3.4, label="+1 làn/chiều"), Line2D([], [], color=EMPH, lw=5.0, label="+2 làn/chiều"),
           Line2D([], [], color=INK, lw=1.3, label="Lõi trung tâm")]
    legend_below(fig, hnd, ncol=3, y=0.04)
    fig.tight_layout()
    save(fig, "F08_S1_milp_plans.png")


# ============================================================================ F09 mô hình A vs B
def fig_AvsB():
    ab = R["expansion"]["S1"]["AvsB"]
    fig = plt.figure(figsize=(13, 6.0))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.05, 1, 1])
    ax = fig.add_subplot(gs[0])
    x = np.arange(len(ab))
    cA = [a["A"]["cost_bil"] for a in ab]
    cB = [a["B"]["cost_bil"] for a in ab]
    ax.bar(x - 0.2, cA, 0.38, color=C1, label="Kế hoạch A (tối ưu làn-km)")
    ax.bar(x + 0.2, cB, 0.38, color=C2, label="Kế hoạch B (tối ưu xây lắp + GPMB)")
    for xi, a, b in zip(x, cA, cB):
        ax.text(xi + 0.2, b, f"−{vn(100 * (1 - b / a))}%", ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_xticks(x, [f"+{a['gain_pct']:.0f}%" for a in ab])
    ax.set_xlabel("Mức tăng năng lực vào lõi (S1)")
    ax.set_ylabel("Chi phí thực (tỷ đồng)")
    ax.yaxis.set_major_formatter(VNF)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", fontsize=9)
    ax.set_title("(a) Cùng mức tăng năng lực: chi phí thực", loc="left", color=INK)
    k = [a for a in ab if abs(a["gain_pct"] - 20) < 1][0]["v"]
    yA, yB = X[f"S1_A_yv_{k}"], X[f"S1_B_yv_{k}"]
    lanesA, lanesB = yA / NET2.dcap, yB / NET2.dcap
    sel = np.where((lanesA > 1e-6) | (lanesB > 1e-6))[0]
    g = unary_union(E2.geometry.iloc[sel]).bounds
    ext = (g[0] - 800, g[1] - 800, g[2] + 800, g[3] + 800)
    for j, (lan, col, nm) in enumerate([(lanesA, C1, "A"), (lanesB, C2, "B")]):
        ax = fig.add_subplot(gs[j + 1])
        d = [a for a in ab if a["v"] == k][0][nm]
        plan_map(ax, np.where(lan > 1e-6, np.ceil(lan - 1e-6), 0), "", ext=ext, color=col)
        ax.set_title(f"({'b' if nm == 'A' else 'c'}) Kế hoạch {nm} cho +20%:\n{vn(d['lane_km'], 1)} làn-km, "
                     f"{vn(d['cost_bil'])} tỷ (GPMB {vn(100 * d['gpmb_bil'] / d['cost_bil'])}%)",
                     loc="left", color=INK, fontsize=10.5)
        scalebar(ax, km=1)
    fig.tight_layout()
    save(fig, "F09_AvsB.png")


if __name__ == "__main__":
    import sys
    todo = [fig_study_area, fig_capacity_price, fig_s1, fig_s2, fig_wards, fig_bench, fig_curves,
            fig_milp, fig_AvsB]
    names = sys.argv[1:]
    for f in todo:
        if names and not any(n in f.__name__ for n in names):
            continue
        print(f.__name__)
        f()
