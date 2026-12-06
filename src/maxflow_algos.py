"""
Cài đặt từ đầu các thuật toán luồng cực đại (để trình bày và kiểm chứng):

  * Ford-Fulkerson với BFS = Edmonds-Karp (1972)       O(V E^2)
  * Dinic (1970): đồ thị phân tầng + luồng chặn          O(V^2 E)

Đồ thị cho bởi danh sách cung (tail, head, cap). Mỗi cung e có cung ngược 2e+1 trong
mạng thặng dư. Hàm trả về (giá trị luồng, luồng trên từng cung, tập S của lát cắt cực tiểu).
"""
from collections import deque

import numpy as np


class Residual:
    """Mạng thặng dư dạng danh sách kề (mảng nối tiếp), cung 2i là cung gốc i, 2i+1 là cung ngược."""

    def __init__(self, n, tail, head, cap):
        m = len(tail)
        self.n = n
        self.to = [0] * (2 * m)
        self.cap = [0] * (2 * m)
        self.adj = [[] for _ in range(n)]
        for i, (u, v, c) in enumerate(zip(tail, head, cap)):
            u, v = int(u), int(v)
            self.to[2 * i], self.cap[2 * i] = v, int(c)
            self.to[2 * i + 1], self.cap[2 * i + 1] = u, 0
            self.adj[u].append(2 * i)
            self.adj[v].append(2 * i + 1)
        self.cap0 = self.cap[0::2]

    def flows(self):
        return np.array([self.cap0[i] - self.cap[2 * i] for i in range(len(self.cap0))])

    def reachable(self, s):
        """Tập đỉnh đến được từ s trong mạng thặng dư = phía S của lát cắt cực tiểu."""
        seen = [False] * self.n
        seen[s] = True
        q = deque([s])
        while q:
            u = q.popleft()
            for a in self.adj[u]:
                v = self.to[a]
                if self.cap[a] > 0 and not seen[v]:
                    seen[v] = True
                    q.append(v)
        return np.array(seen)


def edmonds_karp(n, tail, head, cap, s, t, max_iter=None):
    R = Residual(n, tail, head, cap)
    to, rc, adj = R.to, R.cap, R.adj
    value, it = 0, 0
    while True:
        pred = [-1] * n
        pred[s] = -2
        q = deque([s])
        while q and pred[t] == -1:
            u = q.popleft()
            for a in adj[u]:
                v = to[a]
                if rc[a] > 0 and pred[v] == -1:
                    pred[v] = a
                    q.append(v)
        if pred[t] == -1:
            break
        # lượng tăng = khả năng thặng dư nhỏ nhất trên đường tăng luồng
        b, v = float("inf"), t
        while v != s:
            a = pred[v]
            b = min(b, rc[a])
            v = to[a ^ 1]
        v = t
        while v != s:
            a = pred[v]
            rc[a] -= b
            rc[a ^ 1] += b
            v = to[a ^ 1]
        value += b
        it += 1
        if max_iter and it >= max_iter:
            break
    return value, R.flows(), R.reachable(s), it


def dinic(n, tail, head, cap, s, t):
    R = Residual(n, tail, head, cap)
    to, rc, adj = R.to, R.cap, R.adj
    value, phases = 0, 0
    while True:
        # 1) BFS dựng đồ thị phân tầng
        level = [-1] * n
        level[s] = 0
        q = deque([s])
        while q:
            u = q.popleft()
            for a in adj[u]:
                v = to[a]
                if rc[a] > 0 and level[v] < 0:
                    level[v] = level[u] + 1
                    q.append(v)
        if level[t] < 0:
            break
        phases += 1
        # 2) DFS (không đệ quy) tìm luồng chặn, dùng con trỏ cung hiện tại
        ptr = [0] * n
        while True:
            path = []            # các cung trên đường đi hiện tại
            u = s
            while u != t:
                advanced = False
                while ptr[u] < len(adj[u]):
                    a = adj[u][ptr[u]]
                    v = to[a]
                    if rc[a] > 0 and level[v] == level[u] + 1:
                        path.append(a)
                        u = v
                        advanced = True
                        break
                    ptr[u] += 1
                if not advanced:
                    if u == s:
                        break
                    # quay lui: đỉnh u không còn đường tới t trong đồ thị phân tầng
                    level[u] = -1
                    a = path.pop()
                    u = to[a ^ 1]
                    ptr[u] += 1
            if u != t:
                break
            b = min(rc[a] for a in path)
            for a in path:
                rc[a] -= b
                rc[a ^ 1] += b
            value += b
    return value, R.flows(), R.reachable(s), phases
