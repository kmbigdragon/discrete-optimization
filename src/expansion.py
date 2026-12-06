"""
Bài toán mở rộng năng lực mạng với ngân sách (Fulkerson 1959, "The parametric budget problem").

    max  v
    s.t. luồng x bảo toàn tại mọi nút trung gian, giá trị luồng S -> T bằng v
         0 <= x_e <= c_e + y_e,     0 <= y_e <= u_e         (y_e: năng lực tăng thêm)
         sum_e a_e y_e <= B                                 (a_e: chi phí / 1 xcqđ/h)

Fulkerson: tách mỗi cung thành 2 cung song song (c_e, chi phí 0) và (u_e, chi phí a_e).
Chi phí nhỏ nhất C(v) để đạt luồng v là bài toán luồng chi phí cực tiểu; C(v) lồi, tuyến
tính từng khúc. Đường đi ngắn nhất liên tiếp (SSP) vẽ chính xác toàn bộ C(v), tức v(B).

Cài đặt:
  * parametric_ssp  : SSP với thế vị (Dijkstra, scipy) -> toàn bộ đường cong v(B)
  * solve_lp        : LP liên tục (HiGHS) tại một ngân sách B, để kiểm chứng SSP
  * solve_milp      : số làn mở thêm là số nguyên (0, 1, ..., MAX_ADD_LANES) -> kế hoạch cụ thể
"""
import time

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse.csgraph import dijkstra

from config import MAX_ADD_LANES
from flowtools import INF, maxflow

EPS = 1e-9


def expansion_data(net, model):
    """Chi phí một làn (cost_lane), năng lực một làn (dcap), cận trên u_e, đơn giá a_e."""
    col = {"A": "costA", "B": "costB"}[model]
    cost_lane = net.edges[col].values.astype(float)
    dcap = net.dcap
    ub = net.max_add * dcap
    unit = cost_lane / dcap
    return cost_lane, dcap, ub, unit


# ============================================================================ SSP
def parametric_ssp(net, sources, sinks, model, B_max, v_targets=(), B_targets=(),
                   max_iter=20000, verbose=True, v_stop=None):
    cost_lane, dcap, ub, unit = expansion_data(net, model)
    N, tail, head, cap, S, T = net.with_st(sources, sinks)
    m, M = net.m, len(tail)

    # --- pha 0: luồng cực đại trên mạng hiện trạng (mọi cung chi phí 0)
    v0, _, flow0 = maxflow(N, tail, head, cap, S, T)

    exp_idx = np.where(ub > 0)[0]                     # cung có thể mở rộng
    K0, K1 = M, len(exp_idx)
    # cung xuôi: [0, K0) loại 0 (năng lực hiện trạng); [K0, K0+K1) loại 1 (mở rộng)
    frm = np.concatenate([tail, tail[exp_idx]])
    to_ = np.concatenate([head, head[exp_idx]])
    capf = np.concatenate([cap.astype(float), ub[exp_idx]])
    cst = np.concatenate([np.zeros(M), unit[exp_idx]])
    K = K0 + K1
    flow = np.concatenate([flow0, np.zeros(K1)])
    # mạng thặng dư: cung k (xuôi) và k+K (ngược)
    rfrm = np.concatenate([frm, to_])
    rto = np.concatenate([to_, frm])
    rcap = np.concatenate([capf - flow, flow])
    rcost = np.concatenate([cst, -cst])
    pi = np.zeros(N)

    v, C = float(v0), 0.0
    curve = [(0.0, v)]
    snaps_v, snaps_B = {}, {}
    vt = sorted(v_targets)
    Bt = sorted(B_targets)

    def y_now(extra_path=None, extra=0.0):
        y = np.zeros(m)
        fl = capf[K0:] - rcap[K0:K]                   # luồng trên cung mở rộng
        if extra_path is not None:
            fl = fl.copy()
            for a in extra_path:
                if K0 <= a < K:
                    fl[a - K0] += extra
                elif a >= K + K0:
                    fl[a - K - K0] -= extra
        y[exp_idx] = fl
        return y

    t0 = time.time()
    it = 0
    while it < max_iter and C < B_max and (v_stop is None or v < v_stop):
        act = np.where(rcap > 1e-7)[0]
        w = rcost[act] + pi[rfrm[act]] - pi[rto[act]]
        w = np.maximum(w, 0.0) + EPS
        key = rfrm[act] * N + rto[act]
        order = np.lexsort((w, key))
        key_s = key[order]
        first = np.ones(len(order), bool)
        first[1:] = key_s[1:] != key_s[:-1]
        sel = act[order[first]]
        wsel = w[order[first]]
        G = sp.csr_matrix((wsel, (rfrm[sel], rto[sel])), shape=(N, N))
        dist, pred = dijkstra(G, directed=True, indices=S, return_predecessors=True)
        if not np.isfinite(dist[T]):
            break
        # truy vết đường đi S -> T, lấy cung thặng dư đã chọn cho từng cặp (p, q)
        keys_sel = rfrm[sel] * N + rto[sel]
        path, q = [], T
        while q != S:
            p = pred[q]
            path.append(sel[np.searchsorted(keys_sel, p * N + q)])
            q = p
        path = path[::-1]
        pc = float(sum(rcost[a] for a in path))        # chi phí biên (tỷ đồng / xcqđ/h)
        delta = float(min(rcap[a] for a in path))
        if delta >= INF / 2:
            break
        # ghi lại kế hoạch khi đi qua các mốc ngân sách / mốc luồng
        while Bt and pc > 0 and C + delta * pc >= Bt[0]:
            part = (Bt[0] - C) / pc
            snaps_B[Bt[0]] = dict(v=v + part, B=Bt[0], y=y_now(path, part), marginal=pc)
            Bt.pop(0)
        while vt and v + delta >= vt[0]:
            part = vt[0] - v
            snaps_v[vt[0]] = dict(v=vt[0], B=C + part * pc, y=y_now(path, part), marginal=pc)
            vt.pop(0)
        for a in path:
            rcap[a] -= delta
            rcap[a + K if a < K else a - K] += delta
        v += delta
        C += delta * pc
        curve.append((C, v))
        d = np.where(np.isfinite(dist), dist, dist[T])
        pi += np.minimum(d, dist[T])
        it += 1
        if verbose and it % 200 == 0:
            print(f"    SSP it={it:5d}  B={C:12.2f}  v={v:9.0f}  biên={pc:.4g}  ({time.time() - t0:.1f}s)")
    curve = np.array(curve)
    return dict(v0=v0, curve=curve, snaps_B=snaps_B, snaps_v=snaps_v, iters=it,
                y_final=y_now(), seconds=time.time() - t0)


def v_of_B(curve, B):
    """Giá trị luồng cực đại với ngân sách B (nội suy tuyến tính đường cong SSP)."""
    return np.interp(B, curve[:, 0], curve[:, 1])


# ============================================================================ LP / MILP
def _flow_model(net, sources, sinks, model, B, integer):
    cost_lane, dcap, ub, unit = expansion_data(net, model)
    N, tail, head, cap, S, T = net.with_st(sources, sinks)
    M = len(tail)
    exp_idx = np.where(ub > 0)[0]
    E = len(exp_idx)
    # biến: x (M luồng), w (E: y = dcap*w nếu nguyên, y = w nếu liên tục)
    nv = M + E
    c = np.zeros(nv)
    from_S = np.where(tail == S)[0]
    c[from_S] = -1.0                                  # max tổng luồng ra khỏi S
    # bảo toàn luồng tại các nút thật (0..N-3)
    rows = np.concatenate([tail, head])
    cols = np.concatenate([np.arange(M), np.arange(M)])
    vals = np.concatenate([np.ones(M), -np.ones(M)])
    keep = rows < N - 2
    A_eq = sp.csr_matrix((vals[keep], (rows[keep], cols[keep])), shape=(N - 2, nv))
    # năng lực: x_e - k_e * w_e <= c_e
    kmul = dcap[exp_idx] if integer else np.ones(E)
    r = np.concatenate([np.arange(M), exp_idx])
    cc = np.concatenate([np.arange(M), M + np.arange(E)])
    vv = np.concatenate([np.ones(M), -kmul])
    A_cap = sp.csr_matrix((vv, (r, cc)), shape=(M, nv))
    # ngân sách
    bud = cost_lane[exp_idx] if integer else unit[exp_idx]
    A_b = sp.csr_matrix((bud, (np.zeros(E, int), M + np.arange(E))), shape=(1, nv))
    cons = [LinearConstraint(A_eq, 0, 0),
            LinearConstraint(A_cap, -np.inf, cap.astype(float)),
            LinearConstraint(A_b, -np.inf, B)]
    lo = np.zeros(nv)
    hi = np.concatenate([np.full(M, np.inf),
                         net.max_add[exp_idx] if integer else ub[exp_idx]])
    integrality = np.concatenate([np.zeros(M), np.ones(E) if integer else np.zeros(E)])
    return c, cons, Bounds(lo, hi), integrality, exp_idx, M, kmul


def solve_lp(net, sources, sinks, model, B):
    c, cons, bnds, integ, exp_idx, M, kmul = _flow_model(net, sources, sinks, model, B, False)
    t0 = time.time()
    res = milp(c, constraints=cons, bounds=bnds, integrality=integ, options=dict(disp=False))
    y = np.zeros(net.m)
    y[exp_idx] = res.x[M:]
    return dict(v=-res.fun, y=y, seconds=time.time() - t0, status=res.status)


def solve_milp(net, sources, sinks, model, B, time_limit=300, gap=1e-3):
    c, cons, bnds, integ, exp_idx, M, kmul = _flow_model(net, sources, sinks, model, B, True)
    t0 = time.time()
    res = milp(c, constraints=cons, bounds=bnds, integrality=integ,
               options=dict(disp=False, time_limit=time_limit, mip_rel_gap=gap))
    lanes = np.zeros(net.m)
    lanes[exp_idx] = np.round(res.x[M:])
    return dict(v=-res.fun, lanes=lanes, seconds=time.time() - t0, status=res.status,
                message=res.message, gap=getattr(res, "mip_gap", None))
