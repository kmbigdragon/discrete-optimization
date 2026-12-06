"""Nạp mạng lưới, định nghĩa kịch bản nguồn - đích, luồng cực đại (scipy) và lát cắt cực tiểu."""
import pickle

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import breadth_first_order, maximum_flow

from config import *

INF = 10 ** 8   # năng lực "vô hạn" của cung siêu nguồn / siêu đích


class Net:
    def __init__(self, path=DATA_DIR / "network.pkl"):
        with open(path, "rb") as f:
            d = pickle.load(f)
        self.nodes, self.edges, self.wards = d["nodes"], d["edges"], d["wards"]
        self.n = len(self.nodes)
        assert (self.nodes.index.values == np.arange(self.n)).all()
        self.edges["is_new"] = False
        self._sync()

    def _sync(self):
        e = self.edges
        self.tail = e["u"].values.astype(np.int64)
        self.head = e["v"].values.astype(np.int64)
        self.cap = np.round(e["cap"].values).astype(np.int64)
        self.m = len(e)
        self.expandable = e["hw"].isin(EXPANDABLE_HW).values | e["is_new"].values
        self.dcap = e["dcap"].values.astype(float)
        if "max_add" not in e:
            e["max_add"] = 0
        self.max_add = np.where(e["is_new"].values, e["max_add"].values,
                                np.where(self.expandable, MAX_ADD_LANES, 0)).astype(float)

    def nearest_node(self, lat, lon):
        nd = self.nodes
        return int(np.argmin((nd["lat"].values - lat) ** 2 + ((nd["lon"].values - lon) * np.cos(np.radians(lat))) ** 2))

    def add_candidates(self, links=NEW_LINKS):
        """Thêm cung ứng viên xây mới (năng lực hiện trạng 0) theo hai chiều."""
        import geopandas as gpd
        import pandas as pd
        from shapely.geometry import LineString
        rows = []
        for L in links:
            a, b = self.nearest_node(*L["a"]), self.nearest_node(*L["b"])
            pa = self.nodes.geometry.iloc[a]
            pb = self.nodes.geometry.iloc[b]
            per_lane = L["total_cost_bil"] / (2 * L["lanes_per_dir"])
            for u, v, g in [(a, b, LineString([pa, pb])), (b, a, LineString([pb, pa]))]:
                rows.append(dict(u=u, v=v, key=0, hw="trunk", name1=L["name"], oneway=True,
                                 lanes_dir=0, cap_lane=CAP_DIVIDED, cap=0.0, dcap=float(CAP_DIVIDED),
                                 length=L["length"], structure=True, ward=self.nodes["ward"].iloc[u],
                                 zone=self.nodes["zone"].iloc[u], price=np.nan, price_src="new",
                                 costA=L["length"] / 1000.0, costB=per_lane, costB_build=per_lane,
                                 costB_gpmb=0.0, is_new=True, max_add=L["lanes_per_dir"], geometry=g))
        add = gpd.GeoDataFrame(rows, geometry="geometry", crs=self.edges.crs)
        self.edges = pd.concat([self.edges, add], ignore_index=True)
        self._sync()
        return self

    # ------------------------------------------------------------------ kịch bản
    def scenario(self, name):
        nd = self.nodes
        inside = nd["inside"].values
        if name == "S1":     # cửa ngõ biên vùng nghiên cứu -> lõi trung tâm
            src = ~inside
            snk = nd["core"].values & inside
        elif name == "S2":   # bờ đông (Long Biên) -> bờ tây sông Hồng
            src = (nd["zone"].values == EAST_BANK_ZONE) & inside
            snk = np.isin(nd["zone"].values, [1, 2, 3]) & inside
        else:
            raise ValueError(name)
        return np.where(src)[0], np.where(snk)[0]

    def ward_scenario(self, ward):
        """Từ toàn bộ nút của một phường -> lõi trung tâm."""
        nd = self.nodes
        src = np.where((nd["ward"].values == ward) & nd["inside"].values)[0]
        snk = np.where(nd["core"].values & nd["inside"].values)[0]
        return src, snk

    def with_st(self, sources, sinks, cap=None):
        """Thêm siêu nguồn S = n và siêu đích T = n+1."""
        cap = self.cap if cap is None else cap
        S, T = self.n, self.n + 1
        tail = np.concatenate([self.tail, np.full(len(sources), S), sinks])
        head = np.concatenate([self.head, sources, np.full(len(sinks), T)])
        c = np.concatenate([cap, np.full(len(sources), INF), np.full(len(sinks), INF)])
        return self.n + 2, tail, head, c, S, T


def maxflow(N, tail, head, cap, s, t, method="dinic"):
    """Luồng cực đại bằng scipy (Dinic / Edmonds-Karp, cài đặt C).
    Trả về: giá trị, mặt nạ phía S của lát cắt cực tiểu, luồng trên từng cung."""
    C = sp.csr_matrix((cap.astype(np.int64), (tail, head)), shape=(N, N))
    C.sum_duplicates()
    C = C.astype(np.int32)
    res = maximum_flow(C, s, t, method=method)
    F = res.flow.tocsr()
    R = (C - F).tocsr()
    R.data[R.data <= 0] = 0
    R.eliminate_zeros()
    order = breadth_first_order(R, s, directed=True, return_predecessors=False)
    S = np.zeros(N, bool)
    S[order] = True
    # phân bổ luồng của cặp (i,j) cho các cung song song theo tỉ lệ năng lực
    Fij = np.asarray(F[tail, head]).ravel().astype(float)
    Cij = np.asarray(C[tail, head]).ravel().astype(float)
    flow = np.where(Cij > 0, np.clip(Fij, 0, None) * cap / np.maximum(Cij, 1), 0.0)
    return int(res.flow_value), S, flow


def cut_edges(S, tail, head, m):
    """Chỉ số các cung gốc (0..m-1) đi từ S sang T = các cung của lát cắt cực tiểu."""
    idx = np.arange(m)
    return idx[S[tail[:m]] & ~S[head[:m]]]
