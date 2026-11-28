"""
ỨNG DỤNG GIAO DIỆN TÌM ĐƯỜNG TP.HCM - APACHE HUGEGRAPH (NHÓM 10 - UEH)
Yêu cầu: Python 3 + thư viện 'requests' (tkinter đã có sẵn trong Python trên Windows).
Đặt chung thư mục với locations.csv và routes.csv rồi chạy: python app_tim_duong.py
"""

import collections
import csv
import heapq
import json
import os
import time
import tkinter as tk
from tkinter import messagebox, ttk

import requests

BASE_URL = "http://localhost:8080"
GRAPH_NAME = "hugegraph"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# 1. CÁC HÀM GIAO TIẾP APACHE HUGEGRAPH REST API
# ---------------------------------------------------------------------------
def run_gremlin(query):
    url = f"{BASE_URL}/gremlin"
    payload = {
        "gremlin": query,
        "bindings": {},
        "language": "gremlin-groovy",
        "aliases": {"graph": GRAPH_NAME, "g": f"__g_{GRAPH_NAME}"},
    }
    res = requests.post(url, json=payload, timeout=15)
    res.raise_for_status()
    return res.json()["result"]["data"]


def run_cypher(query):
    url = f"{BASE_URL}/graphs/{GRAPH_NAME}/cypher"
    headers = {"Content-Type": "application/json"}
    res = requests.post(
        url, data=query, headers=headers, auth=("admin", "admin"), timeout=15
    )
    res.raise_for_status()
    return res.json()["result"]["data"]


def check_server_online():
    try:
        res = requests.get(f"{BASE_URL}/graphs", timeout=3)
        return res.status_code == 200
    except requests.RequestException:
        return False


def load_csv_local():
    loc_path = os.path.join(SCRIPT_DIR, "locations.csv")
    route_path = os.path.join(SCRIPT_DIR, "routes.csv")

    locations = []
    with open(loc_path, mode="r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            locations.append(
                {
                    "name": row["name"].strip(),
                    "district": row["district"].strip(),
                    "type": row["type"].strip(),
                }
            )

    routes = []
    with open(route_path, mode="r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            routes.append(
                {
                    "source": row["source"].strip(),
                    "target": row["target"].strip(),
                    "distance": float(row["distance"]),
                    "time": float(row["time"]),
                    "road_type": row["road_type"].strip(),
                }
            )
    return locations, routes


def reload_data_to_hugegraph(locations, routes):
    schema_script = """
    schema = graph.schema()
    schema.propertyKey("name").asText().ifNotExist().create()
    schema.propertyKey("district").asText().ifNotExist().create()
    schema.propertyKey("type").asText().ifNotExist().create()
    schema.propertyKey("distance").asDouble().ifNotExist().create()
    schema.propertyKey("time").asDouble().ifNotExist().create()
    schema.propertyKey("road_type").asText().ifNotExist().create()

    schema.vertexLabel("location")
          .properties("name", "district", "type")
          .primaryKeys("name")
          .ifNotExist().create()

    schema.edgeLabel("Route")
          .sourceLabel("location")
          .targetLabel("location")
          .properties("distance", "time", "road_type")
          .ifNotExist().create()
    """
    run_gremlin(schema_script)
    run_gremlin("g.E().drop(); g.V().drop();")

    for loc in locations:
        q = (
            f"graph.addVertex(T.label, 'location', "
            f"'name', '{loc['name']}', 'district', '{loc['district']}', 'type', '{loc['type']}')"
        )
        run_gremlin(q)

    for r in routes:
        q = (
            f"v1 = g.V().has('location', 'name', '{r['source']}').next();"
            f"v2 = g.V().has('location', 'name', '{r['target']}').next();"
            f"v1.addEdge('Route', v2, 'distance', {r['distance']}, 'time', {r['time']}, 'road_type', '{r['road_type']}')"
        )
        run_gremlin(q)


def get_vertex_id_map():
    res = requests.get(
        f"{BASE_URL}/graphs/{GRAPH_NAME}/graph/vertices?label=location", timeout=10
    )
    res.raise_for_status()
    name_to_id, id_to_name = {}, {}
    for v in res.json().get("vertices", []):
        vid = v["id"]
        vname = v["properties"]["name"]
        name_to_id[vname] = vid
        id_to_name[vid] = vname
    return name_to_id, id_to_name


def hugegraph_find_path(start_name, end_name, mode):
    name_to_id, id_to_name = get_vertex_id_map()
    if start_name not in name_to_id or end_name not in name_to_id:
        raise ValueError(
            "Chưa có dữ liệu trên HugeGraph. Hãy bấm nút 'Nạp lại dữ liệu CSV' trước!"
        )

    src_id = json.dumps(name_to_id[start_name])
    dst_id = json.dumps(name_to_id[end_name])

    t0 = time.perf_counter()
    if mode == "bfs":
        res = requests.get(
            f"{BASE_URL}/graphs/{GRAPH_NAME}/traversers/shortestpath",
            params={
                "source": src_id,
                "target": dst_id,
                "direction": "BOTH",
                "max_depth": 10,
            },
            timeout=10,
        ).json()
        path = [id_to_name[vid] for vid in res.get("path", [])]
        metric = len(path)
    else:
        weight_field = "distance" if mode == "distance" else "time"
        res = requests.get(
            f"{BASE_URL}/graphs/{GRAPH_NAME}/traversers/weightedshortestpath",
            params={
                "source": src_id,
                "target": dst_id,
                "direction": "BOTH",
                "weight": weight_field,
                "max_depth": 10,
            },
            timeout=10,
        ).json()
        path_data = res.get("path", {})
        path = [id_to_name[vid] for vid in path_data.get("vertices", [])]
        metric = float(path_data.get("weight", 0.0))
    elapsed_ms = (time.perf_counter() - t0) * 1000
    return path, metric, elapsed_ms


# ---------------------------------------------------------------------------
# 2. THUẬT TOÁN PYTHON THUẦN ĐỂ ĐỐI CHIẾU
# ---------------------------------------------------------------------------
def python_find_path(routes, start_name, end_name, mode):
    t0 = time.perf_counter()
    graph = collections.defaultdict(list)
    weight_key = "time" if mode == "time" else "distance"
    for r in routes:
        w = r[weight_key]
        graph[r["source"]].append((r["target"], w))
        graph[r["target"]].append((r["source"], w))

    if mode == "bfs":
        queue = collections.deque([[start_name]])
        visited = {start_name}
        best_path = []
        while queue:
            path = queue.popleft()
            if path[-1] == end_name:
                best_path = path
                break
            for nxt, _ in graph[path[-1]]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(path + [nxt])
        metric = len(best_path)
    else:
        pq = [(0.0, start_name, [start_name])]
        visited = set()
        best_path, metric = [], float("inf")
        while pq:
            cost, node, path = heapq.heappop(pq)
            if node in visited:
                continue
            visited.add(node)
            if node == end_name:
                best_path, metric = path, cost
                break
            for nxt, w in graph[node]:
                if nxt not in visited:
                    heapq.heappush(pq, (cost + w, nxt, path + [nxt]))

    elapsed_ms = (time.perf_counter() - t0) * 1000
    return best_path, metric, elapsed_ms


# ---------------------------------------------------------------------------
# 3. GIAO DIỆN CỬA SỔ TKINTER
# ---------------------------------------------------------------------------
class TrafficApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Tìm đường TP.HCM · Apache HugeGraph (Nhóm 10 - UEH)")
        self.root.geometry("760x560")
        self.root.configure(bg="#F1F5F9")
        self.root.resizable(False, False)

        try:
            self.locations, self.routes = load_csv_local()
        except FileNotFoundError:
            messagebox.showerror(
                "Thiếu tệp dữ liệu",
                "Không tìm thấy locations.csv hoặc routes.csv trong cùng thư mục với app_tim_duong.py!",
            )
            self.root.destroy()
            return

        self.location_names = [loc["name"] for loc in self.locations]
        self._build_ui()
        self._refresh_status()

    def _build_ui(self):
        # Header
        header = tk.Frame(self.root, bg="#0F172A", height=74)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="APACHE HUGEGRAPH · TÌM ĐƯỜNG GIAO THÔNG TP.HCM",
            font=("Segoe UI", 14, "bold"),
            fg="#FFFFFF",
            bg="#0F172A",
        ).pack(anchor="w", padx=20, pady=(12, 2))

        tk.Label(
            header,
            text="Đồ án Lý thuyết đồ thị · Nhóm 10 (K51 KHMT - UEH) · Đối chiếu BFS, Dijkstra & Cypher",
            font=("Segoe UI", 9),
            fg="#94A3B8",
            bg="#0F172A",
        ).pack(anchor="w", padx=20)

        # Status bar
        status_frame = tk.Frame(self.root, bg="#F1F5F9")
        status_frame.pack(fill="x", padx=20, pady=(12, 6))

        self.status_lbl = tk.Label(
            status_frame,
            text="Đang kiểm tra kết nối HugeGraph Server...",
            font=("Segoe UI", 9, "bold"),
            bg="#F1F5F9",
            fg="#475569",
        )
        self.status_lbl.pack(side="left")

        tk.Button(
            status_frame,
            text="Nạp lại CSV lên HugeGraph",
            font=("Segoe UI", 9),
            bg="#E2E8F0",
            fg="#0F172A",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._on_reload_csv,
        ).pack(side="right")

        # Control Card
        card = tk.Frame(self.root, bg="#FFFFFF", bd=0, highlightthickness=1, highlightbackground="#CBD5E1")
        card.pack(fill="x", padx=20, pady=6)

        row1 = tk.Frame(card, bg="#FFFFFF")
        row1.pack(fill="x", padx=16, pady=(14, 8))

        tk.Label(row1, text="Điểm đi:", font=("Segoe UI", 10, "bold"), bg="#FFFFFF", fg="#0F172A").pack(side="left")
        self.start_var = tk.StringVar(value="BenThanh")
        ttk.Combobox(
            row1, textvariable=self.start_var, values=self.location_names, state="readonly", width=22, font=("Segoe UI", 10)
        ).pack(side="left", padx=(8, 24))

        tk.Label(row1, text="Điểm đến:", font=("Segoe UI", 10, "bold"), bg="#FFFFFF", fg="#0F172A").pack(side="left")
        self.end_var = tk.StringVar(value="SuoiTien")
        ttk.Combobox(
            row1, textvariable=self.end_var, values=self.location_names, state="readonly", width=22, font=("Segoe UI", 10)
        ).pack(side="left", padx=8)

        row2 = tk.Frame(card, bg="#FFFFFF")
        row2.pack(fill="x", padx=16, pady=6)

        tk.Label(row2, text="Tiêu chí:", font=("Segoe UI", 10, "bold"), bg="#FFFFFF", fg="#0F172A").pack(side="left", padx=(0, 10))
        self.mode_var = tk.StringVar(value="distance")
        for text, val in [
            ("Ít trạm nhất (BFS)", "bfs"),
            ("Ngắn nhất theo km (Dijkstra)", "distance"),
            ("Nhanh nhất theo phút (Dijkstra)", "time"),
        ]:
            tk.Radiobutton(
                row2,
                text=text,
                variable=self.mode_var,
                value=val,
                bg="#FFFFFF",
                activebackground="#FFFFFF",
                font=("Segoe UI", 9),
                fg="#1E293B",
            ).pack(side="left", padx=8)

        row3 = tk.Frame(card, bg="#FFFFFF")
        row3.pack(fill="x", padx=16, pady=(8, 14))

        tk.Button(
            row3,
            text="Tìm đường & Đối chiếu",
            font=("Segoe UI", 10, "bold"),
            bg="#2563EB",
            fg="#FFFFFF",
            activebackground="#1D4ED8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=18,
            pady=7,
            cursor="hand2",
            command=self._on_find_path,
        ).pack(side="left")

        tk.Button(
            row3,
            text="Chạy thử truy vấn Cypher",
            font=("Segoe UI", 10, "bold"),
            bg="#0F766E",
            fg="#FFFFFF",
            activebackground="#115E59",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=16,
            pady=7,
            cursor="hand2",
            command=self._on_run_cypher,
        ).pack(side="left", padx=12)

        # Output Box
        out_card = tk.Frame(self.root, bg="#FFFFFF", highlightthickness=1, highlightbackground="#CBD5E1")
        out_card.pack(fill="both", expand=True, padx=20, pady=(6, 16))

        tk.Label(
            out_card,
            text="KẾT QUẢ THỰC NGHIỆM & ĐỐI CHIẾU",
            font=("Segoe UI", 9, "bold"),
            bg="#FFFFFF",
            fg="#475569",
        ).pack(anchor="w", padx=14, pady=(10, 4))

        self.output_box = tk.Text(
            out_card,
            font=("Consolas", 10),
            bg="#F8FAFC",
            fg="#0F172A",
            relief="flat",
            padx=12,
            pady=10,
            wrap="word",
        )
        self.output_box.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self._write_output(
            "Sẵn sàng! Hãy chọn Điểm đi, Điểm đến và bấm 'Tìm đường & Đối chiếu'.\n"
            "(Nếu vừa mới khởi động lại Docker, hãy bấm 'Nạp lại CSV lên HugeGraph' trước.)"
        )

    def _write_output(self, text):
        self.output_box.config(state="normal")
        self.output_box.delete("1.0", "end")
        self.output_box.insert("1.0", text)
        self.output_box.config(state="disabled")

    def _refresh_status(self):
        if check_server_online():
            self.status_lbl.config(
                text="● HugeGraph Server: Đang chạy (localhost:8080)", fg="#15803D"
            )
        else:
            self.status_lbl.config(
                text="● HugeGraph Server: Chưa kết nối — Hãy bật Docker Desktop!",
                fg="#DC2626",
            )

    def _on_reload_csv(self):
        self._refresh_status()
        if not check_server_online():
            messagebox.showwarning(
                "Chưa bật Server",
                "Không kết nối được tới HugeGraph Server (cổng 8080). Bạn hãy mở Docker Desktop và bật container hugegraph-server trước!",
            )
            return
        try:
            self._write_output("Đang tạo Schema và nạp 10 địa điểm + 15 tuyến đường lên HugeGraph...")
            self.root.update()
            reload_data_to_hugegraph(self.locations, self.routes)
            self._write_output(
                "Nạp dữ liệu thành công!\n"
                f"- Số đỉnh đã nạp : {len(self.locations)} địa điểm (locations.csv)\n"
                f"- Số cạnh đã nạp : {len(self.routes)} tuyến đường (routes.csv)\n\n"
                "Bây giờ bạn có thể bấm 'Tìm đường & Đối chiếu' hoặc 'Chạy thử truy vấn Cypher'."
            )
        except Exception as e:
            messagebox.showerror("Lỗi nạp dữ liệu", str(e))

    def _on_find_path(self):
        start = self.start_var.get()
        end = self.end_var.get()
        mode = self.mode_var.get()

        if start == end:
            messagebox.showinfo("Trùng địa điểm", "Điểm đi và Điểm đến đang giống nhau. Hãy chọn 2 địa điểm khác nhau!")
            return

        self._refresh_status()
        if not check_server_online():
            messagebox.showwarning(
                "Chưa bật Server",
                "Không kết nối được tới HugeGraph Server (cổng 8080). Hãy mở Docker Desktop trước!",
            )
            return

        try:
            hg_path, hg_val, hg_ms = hugegraph_find_path(start, end, mode)
            py_path, py_val, py_ms = python_find_path(self.routes, start, end, mode)

            if mode == "bfs":
                title = "BFS — TÌM ĐƯỜNG ÍT TRẠM NHẤT"
                hg_str = f"{int(hg_val)} trạm"
                py_str = f"{int(py_val)} trạm"
                matched = len(hg_path) == len(py_path)
            elif mode == "distance":
                title = "DIJKSTRA — TÌM ĐƯỜNG NGẮN NHẤT THEO KM"
                hg_str = f"{hg_val:.1f} km"
                py_str = f"{py_val:.1f} km"
                matched = abs(hg_val - py_val) < 1e-6
            else:
                title = "DIJKSTRA — TÌM ĐƯỜNG NHANH NHẤT THEO PHÚT"
                hg_str = f"{hg_val:.1f} phút"
                py_str = f"{py_val:.1f} phút"
                matched = abs(hg_val - py_val) < 1e-6

            verdict = "KHỚP 100% GIỮA HUGEGRAPH VÀ PYTHON THUẦN" if matched else "CÓ CHÊNH LỆCH — CẦN KIỂM TRA LẠI"

            result_text = (
                f"=== {title} ===\n"
                f"Tuyến yêu cầu : {start}  --->  {end}\n"
                f"{'-' * 66}\n"
                f"[1] APACHE HUGEGRAPH (REST API):\n"
                f"    Lộ trình  : {' -> '.join(hg_path)}\n"
                f"    Kết quả   : {hg_str}\n"
                f"    Thời gian : {hg_ms:.2f} ms\n\n"
                f"[2] PYTHON THUẦN (ĐỐI CHIẾU):\n"
                f"    Lộ trình  : {' -> '.join(py_path)}\n"
                f"    Kết quả   : {py_str}\n"
                f"    Thời gian : {py_ms:.2f} ms\n"
                f"{'-' * 66}\n"
                f"KẾT LUẬN: {verdict}"
            )
            self._write_output(result_text)
        except Exception as e:
            messagebox.showerror("Lỗi truy vấn", str(e))

    def _on_run_cypher(self):
        start = self.start_var.get()
        self._refresh_status()
        if not check_server_online():
            messagebox.showwarning(
                "Chưa bật Server",
                "Không kết nối được tới HugeGraph Server (cổng 8080). Hãy mở Docker Desktop trước!",
            )
            return

        try:
            q1 = "MATCH (n:location) RETURN n.name AS dia_diem LIMIT 10"
            q2 = f"MATCH (a:location {{name: '{start}'}})-[:Route]-(b:location) RETURN b.name AS noi_truc_tiep"

            t0 = time.perf_counter()
            nodes = [item["dia_diem"] for item in run_cypher(q1)]
            neighbors = [item["noi_truc_tiep"] for item in run_cypher(q2)]
            elapsed_ms = (time.perf_counter() - t0) * 1000

            neighbor_str = ", ".join(neighbors) if neighbors else "(Không có tuyến nào nối trực tiếp với địa điểm này)"
            result_text = (
                "=== DEMO TRUY VẤN OPENCYPHER QUA REST API (/cypher) ===\n"
                f"{'-' * 66}\n"
                f"Câu lệnh 1:\n  {q1}\n"
                f"-> Kết quả ({len(nodes)} đỉnh): {', '.join(nodes)}\n\n"
                f"Câu lệnh 2 (từ điểm đang chọn '{start}'):\n  {q2}\n"
                f"-> Kết quả: {neighbor_str}\n"
                f"{'-' * 66}\n"
                f"Trạng thái: HTTP 200 OK · Thời gian phản hồi: {elapsed_ms:.2f} ms"
            )
            self._write_output(result_text)
        except Exception as e:
            messagebox.showerror("Lỗi chạy Cypher", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = TrafficApp(root)
    root.mainloop()