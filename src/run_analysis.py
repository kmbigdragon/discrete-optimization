"""
Chạy toàn bộ phân tích và lưu kết quả vào results/:

  1. Thống kê mạng lưới
  2. So sánh thuật toán luồng cực đại (tự cài đặt vs networkx vs scipy)
  3. Kịch bản S1 (cửa ngõ -> lõi) và S2 (qua sông Hồng): luồng cực đại, lát cắt cực tiểu
  4. Năng lực tiếp cận lõi của từng phường + tần suất xuất hiện trong lát cắt
  5. Mở rộng tối ưu (Fulkerson 1959): đường cong v(B), kiểm chứng LP, mô hình A vs B
  6. Kế hoạch số làn nguyên (MILP) tại các mức ngân sách tham chiếu

    python src/run_analysis.py            (khoảng 15-20 phút, phần lớn là MILP)
    python src/run_analysis.py --fast     (bỏ qua MILP và Edmonds-Karp thuần Python)
"""
import json
import pickle
import sys
import time

import networkx as nx
import numpy as np
import pandas as pd

from config import *
from expansion import expansion_data, parametric_ssp, solve_lp, solve_milp, v_of_B
from flowtools import Net, cut_edges, maxflow
from maxflow_algos import dinic, edmonds_karp

FAST = "--fast" in sys.argv
OUT_DIR.mkdir(exist_ok=True)
R = {}            # kết quả dạng số -> results.json
EDGE = {}         # mảng theo cung -> edge_results.pkl


def jsonable(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    return o


def by_street(df, value_cols):
    """Gộp các cung theo tên phố (cung không tên -> 'đường không tên')."""
    d = df.copy()
    d["street"] = d["name1"].replace("", "(đường không tên)")
    return d.groupby("street", sort=False)[value_cols].sum().sort_values(value_cols[0], ascending=False)


net = Net()
E = net.edges
print(f"Mạng lưới: {net.n} nút, {net.m} cung")

# ============================================================================ 1. thống kê
R["network"] = dict(
    nodes=net.n, edges=net.m, km_oneway=float(E["length"].sum() / 1000),
    km_by_class={k: float(v) for k, v in (E.groupby("hw")["length"].sum() / 1000).items()},
    n_by_class={k: int(v) for k, v in E.groupby("hw").size().items()},
    cap_by_class={k: float(v) for k, v in E.groupby("hw")["cap"].median().items()},
    wards=len(net.wards), area_km2=float(net.wards["area_km2"].sum()),
    core_wards=net.wards.loc[net.wards.core, "name"].tolist(),
    core_area_km2=float(net.wards.loc[net.wards.core, "area_km2"].sum()),
    structures=int(E["structure"].sum()),
    expandable_edges=int(net.expandable.sum()),
    price_src_share={k: float(v) for k, v in (E.groupby("price_src")["length"].sum() / E["length"].sum()).items()},
    price_named_match=float(E.loc[(E.name1 != "") & E.price_src.isin(["street", "alley_vt2"]), "length"].sum()
                            / E.loc[E.name1 != "", "length"].sum()),
    price_median_by_zone={int(k): float(v) for k, v in
                          pd.read_csv(DATA_DIR / "landprice_hn2026.csv").query("land_type == 'Đất ở'")
                          .groupby("zone")["vt1"].median().items()},
    price_rows=int(len(pd.read_csv(DATA_DIR / "landprice_hn2026.csv"))),
)
print(json.dumps(R["network"], ensure_ascii=False, indent=1)[:1500])

# ============================================================================ 2 + 3. kịch bản
R["scenarios"], R["bench"] = {}, {}
for sc in ["S1", "S2"]:
    src, snk = net.scenario(sc)
    N, ta, he, c, S, T = net.with_st(src, snk)
    t0 = time.perf_counter()
    v, Smask, flow = maxflow(N, ta, he, c, S, T, method="dinic")
    t_sp = time.perf_counter() - t0
    ce = cut_edges(Smask, ta, he, net.m)
    cut_tab = by_street(E.iloc[ce], ["cap", "length"])
    R["scenarios"][sc] = dict(sources=len(src), sinks=len(snk), maxflow=v,
                              cut_capacity=float(net.cap[ce].sum()), cut_edges=len(ce),
                              cut_by_street=cut_tab.reset_index().to_dict("records"),
                              cut_struct_share=float(net.cap[ce][E["structure"].values[ce]].sum() / net.cap[ce].sum()))
    EDGE[f"{sc}_flow"] = flow[:net.m]
    EDGE[f"{sc}_cut"] = ce
    EDGE[f"{sc}_src"], EDGE[f"{sc}_snk"] = src, snk
    print(f"\n[{sc}] nguồn={len(src)} đích={len(snk)}  luồng cực đại = {v} xcqđ/h, "
          f"lát cắt: {len(ce)} cung, năng lực {net.cap[ce].sum()}")
    print(cut_tab.head(15).to_string())

    # ---- so sánh thuật toán (cùng một bài toán, cùng giá trị)
    bench = []

    def rec(name, impl, fn):
        t0 = time.perf_counter()
        val = fn()
        dt = time.perf_counter() - t0
        bench.append(dict(algo=name, impl=impl, value=int(val), seconds=dt))
        print(f"   {name:28s} {impl:16s} v={int(val):7d}  {dt:8.3f}s")

    rec("Dinic", "scipy (C)", lambda: maxflow(N, ta, he, c, S, T, "dinic")[0])
    rec("Edmonds-Karp", "scipy (C)", lambda: maxflow(N, ta, he, c, S, T, "edmonds_karp")[0])
    rec("Dinic", "tự cài (Python)", lambda: dinic(N, ta, he, c, S, T)[0])
    if not FAST:
        rec("Edmonds-Karp", "tự cài (Python)", lambda: edmonds_karp(N, ta, he, c, S, T)[0])
    Gx = nx.DiGraph()
    agg = pd.DataFrame(dict(u=ta, v=he, c=c)).groupby(["u", "v"])["c"].sum()
    Gx.add_weighted_edges_from(((u, v, int(w)) for (u, v), w in agg.items()), weight="capacity")
    from networkx.algorithms import flow as nxf
    for nm, f in [("Preflow-push", nxf.preflow_push), ("Dinic", nxf.dinitz),
                  ("Boykov-Kolmogorov", nxf.boykov_kolmogorov), ("Edmonds-Karp", nxf.edmonds_karp)]:
        if FAST and nm == "Edmonds-Karp":
            continue
        rec(nm, "networkx", lambda f=f: nx.maximum_flow_value(Gx, S, T, flow_func=f))
    R["bench"][sc] = bench

# ============================================================================ 4. phường -> lõi
print("\n[Phường -> lõi]")
noncore = net.wards.loc[~net.wards.core, "name"].tolist()
freq = np.zeros(net.m)
ward_rows = []
for w in noncore:
    src, snk = net.ward_scenario(w)
    N, ta, he, c, S, T = net.with_st(src, snk)
    v, Smask, _ = maxflow(N, ta, he, c, S, T)
    ce = cut_edges(Smask, ta, he, net.m)
    freq[ce] += 1
    capc = net.cap[ce].astype(float)
    at_src = E["ward"].values[ce] == w
    nd_head_core = net.nodes["core"].values[net.head[ce]]
    loc_src = capc[at_src].sum() / capc.sum()
    loc_core = capc[~at_src & nd_head_core].sum() / capc.sum()
    loc_mid = 1 - loc_src - loc_core
    struct = capc[E["structure"].values[ce]].sum() / capc.sum()
    zone = int(net.wards.set_index("name").loc[w, "zone"])
    ward_rows.append(dict(ward=w, zone=zone, maxflow=v, cut_edges=len(ce), share_src=loc_src,
                          share_core=loc_core, share_mid=loc_mid, share_struct=struct,
                          area_km2=float(net.wards.set_index("name").loc[w, "area_km2"])))
wards_df = pd.DataFrame(ward_rows).sort_values("maxflow")
print(wards_df.round(2).to_string())
R["wards"] = wards_df.to_dict("records")
EDGE["cut_freq"] = freq

# ============================================================================ 5. mở rộng (Fulkerson)
net.add_candidates()
E = net.edges
EDGE["edges_with_new"] = E[["u", "v", "name1", "hw", "length", "is_new"]].copy()
R["candidates"] = E.loc[E.is_new, ["u", "v", "name1", "length", "costB", "max_add"]].to_dict("records")


def plan_table(y, label):
    """Kế hoạch mở rộng (y: năng lực tăng thêm từng cung) -> bảng theo phố + tổng hợp."""
    lanes = y / net.dcap
    idx = np.where(lanes > 1e-6)[0]
    d = E.iloc[idx][["name1", "hw", "zone", "length", "structure", "is_new", "price"]].copy()
    d["lanes"] = lanes[idx]
    d["dcap"] = y[idx]
    d["lane_km"] = lanes[idx] * E["length"].values[idx] / 1000
    d["cost_bil"] = lanes[idx] * E["costB"].values[idx]
    d["gpmb_bil"] = lanes[idx] * E["costB_gpmb"].values[idx]
    tot = dict(label=label, n_edges=len(idx), lane_km=float(d["lane_km"].sum()),
               cost_bil=float(d["cost_bil"].sum()), gpmb_bil=float(d["gpmb_bil"].sum()),
               build_bil=float(d["cost_bil"].sum() - d["gpmb_bil"].sum()),
               struct_cost=float(d.loc[d.structure, "cost_bil"].sum()),
               mean_price=float(np.average(d["price"].fillna(0), weights=d["lane_km"])) if len(d) else 0.0)
    return d, tot


R["expansion"] = {}
SETUP = {
    "S1": dict(B_targets=[500, 1000, 2000, 2538, 5000, 7211, 10000, 15000], B_max=20000,
               v_fac=[1.05, 1.10, 1.20, 1.30, 1.40]),
    "S2": dict(B_targets=[500, 1000, 2538, 5000, 7211, 10000, 20000], B_max=30000,
               v_fac=[1.25, 1.50, 1.75, 2.00]),
}
for sc, cfg in SETUP.items():
    src, snk = net.scenario(sc)
    res = {}
    for model in ["B", "A"]:
        print(f"\n[{sc}] SSP tham số, mô hình {model}")
        v0 = R["scenarios"][sc]["maxflow"]
        vt = [round(v0 * f) for f in cfg["v_fac"]]
        Bmax = cfg["B_max"] if model == "B" else 1e9
        r = parametric_ssp(net, src, snk, model, Bmax, v_targets=vt,
                           B_targets=cfg["B_targets"] if model == "B" else [],
                           max_iter=20000, verbose=False,
                           v_stop=(max(vt) + 1) if model == "A" else None)
        print(f"   v0={r['v0']}  vòng lặp={r['iters']}  {r['seconds']:.1f}s  cuối: B={r['curve'][-1, 0]:.1f}, v={r['curve'][-1, 1]:.0f}")
        res[model] = r
        EDGE[f"{sc}_{model}_curve"] = r["curve"]
        for k, s in r["snaps_v"].items():
            EDGE[f"{sc}_{model}_yv_{k}"] = s["y"]
        for k, s in r["snaps_B"].items():
            EDGE[f"{sc}_{model}_yB_{k}"] = s["y"]
    out = dict(v0=res["B"]["v0"], curveB=res["B"]["curve"], curveA=res["A"]["curve"],
               itersB=res["B"]["iters"], secB=res["B"]["seconds"],
               itersA=res["A"]["iters"], secA=res["A"]["seconds"])
    # --- giá trị theo các mức ngân sách + chi phí biên
    out["budget_table"] = []
    for B in cfg["B_targets"]:
        s = res["B"]["snaps_B"].get(B)
        if s is None:
            continue
        d, tot = plan_table(s["y"], f"B={B}")
        out["budget_table"].append(dict(B=B, v=s["v"], gain=s["v"] - out["v0"],
                                        marginal_bil_per_1000=s["marginal"] * 1000, **tot))
        d.to_csv(OUT_DIR / f"plan_{sc}_ssp_B{B}.csv", index=False, encoding="utf-8")
    # --- kiểm chứng LP (HiGHS) tại 3 mức ngân sách
    out["lp_check"] = []
    for B in cfg["B_targets"][1:6:2]:
        lp = solve_lp(net, src, snk, "B", B)
        out["lp_check"].append(dict(B=B, v_ssp=float(v_of_B(res["B"]["curve"], B)), v_lp=lp["v"],
                                    lp_seconds=lp["seconds"]))
        print(f"   kiểm chứng B={B}: SSP {v_of_B(res['B']['curve'], B):.1f}  LP {lp['v']:.1f}  ({lp['seconds']:.1f}s)")
    # --- mô hình A (chỉ hạ tầng, làn-km) vs B (xây lắp + GPMB) tại cùng mức tăng luồng
    out["AvsB"] = []
    for k in sorted(res["B"]["snaps_v"]):
        if k not in res["A"]["snaps_v"]:
            continue
        dA, tA = plan_table(res["A"]["snaps_v"][k]["y"], "A")
        dB, tB = plan_table(res["B"]["snaps_v"][k]["y"], "B")
        out["AvsB"].append(dict(v=k, gain_pct=100 * (k / out["v0"] - 1), A=tA, B=tB))
        dA.to_csv(OUT_DIR / f"plan_{sc}_A_v{k}.csv", index=False, encoding="utf-8")
        dB.to_csv(OUT_DIR / f"plan_{sc}_B_v{k}.csv", index=False, encoding="utf-8")
        print(f"   +{100 * (k / out['v0'] - 1):.0f}%: A -> {tA['lane_km']:.2f} làn-km, {tA['cost_bil']:.0f} tỷ | "
              f"B -> {tB['lane_km']:.2f} làn-km, {tB['cost_bil']:.0f} tỷ")
    # --- cầu mới được chọn từ mức ngân sách nào?
    new_idx = np.where(E["is_new"].values)[0]
    first_new = None
    for B in cfg["B_targets"]:
        y = EDGE.get(f"{sc}_B_yB_{B}")
        if y is not None and y[new_idx].sum() > 1e-6:
            first_new = B
            break
    out["new_link_first_budget"] = first_new
    R["expansion"][sc] = out

# ============================================================================ 6. MILP số làn nguyên
R["milp"] = []
if not FAST:
    for sc, B in [("S2", 2538), ("S1", 2000), ("S1", 7211)]:
        src, snk = net.scenario(sc)
        print(f"\n[{sc}] MILP số làn nguyên, B = {B} tỷ")
        r = solve_milp(net, src, snk, "B", B, time_limit=300)
        d, tot = plan_table(r["lanes"] * net.dcap, f"MILP {sc} B={B}")
        lp = solve_lp(net, src, snk, "B", B)
        d.to_csv(OUT_DIR / f"plan_{sc}_milp_B{B}.csv", index=False, encoding="utf-8")
        EDGE[f"{sc}_milp_{B}"] = r["lanes"]
        st = by_street(d, ["lanes", "dcap", "cost_bil", "gpmb_bil", "length"])
        R["milp"].append(dict(scenario=sc, B=B, v=r["v"], v_lp=lp["v"], v0=R["scenarios"][sc]["maxflow"],
                              seconds=r["seconds"], status=int(r["status"]), message=str(r["message"]),
                              gap=r["gap"], **tot, by_street=st.reset_index().to_dict("records")))
        print(f"   v={r['v']:.0f} (LP {lp['v']:.0f}), {tot['n_edges']} cung, {tot['cost_bil']:.0f} tỷ, "
              f"{r['seconds']:.0f}s, {r['message']}")
        print(st.head(12).round(1).to_string())

with open(OUT_DIR / "results.json", "w", encoding="utf-8") as f:
    json.dump(jsonable(R), f, ensure_ascii=False, indent=1)
with open(OUT_DIR / "edge_results.pkl", "wb") as f:
    pickle.dump(EDGE, f)
print(f"\nĐã lưu {OUT_DIR / 'results.json'} và edge_results.pkl")
