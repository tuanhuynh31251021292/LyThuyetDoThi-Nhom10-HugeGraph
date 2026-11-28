"""
ĐỒ ÁN LÝ THUYẾT ĐỒ THỊ - NHÓM 10 (LỚP K51 KHOA HỌC MÁY TÍNH - UEH)
Đề tài: Hệ quản trị cơ sở dữ liệu đồ thị Apache HugeGraph và ứng dụng
Mô tả:
 1. Khởi tạo Schema (location, Route) trên Apache HugeGraph Server (1.3.0)
 2. Đọc dữ liệu từ locations.csv (10 đỉnh) và routes.csv (15 cạnh) nạp lên HugeGraph
 3. Demo truy vấn khai báo bằng ngôn ngữ Cypher (openCypher) qua REST API
 4. Gọi API thuật toán BFS (shortestpath) và Dijkstra (weightedshortestpath) trên HugeGraph
 5. Đối chiếu kết quả với thuật toán BFS & Dijkstra viết bằng Python thuần
"""

import collections
import csv
import heapq
import json
import os
import requests

BASE_URL = "http://localhost:8080"
GRAPH_NAME = "hugegraph"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def run_gremlin(query):
    """Gửi câu lệnh Gremlin trực tiếp tới HugeGraph Server qua REST API."""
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
    """Gửi câu lệnh Cypher (openCypher) tới HugeGraph Server qua REST API."""
    url = f"{BASE_URL}/graphs/{GRAPH_NAME}/cypher"
    headers = {"Content-Type": "application/json"}
    # HugeGraph 1.2.0 - 1.7.0 yêu cầu header Authorization ngay cả khi chưa bật mật khẩu
    res = requests.post(url, data=query, headers=headers, auth=("admin", "admin"), timeout=15)
    res.raise_for_status()
    return res.json()["result"]["data"]


def init_schema():
    print("[1/5] Đang khởi tạo Schema trên Apache HugeGraph...")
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
    print(" -> Khởi tạo Schema thành công!")


def load_csv_to_hugegraph():
    print("[2/5] Đang nạp dữ liệu từ locations.csv và routes.csv lên HugeGraph...")
    # Xóa dữ liệu cũ để tránh trùng lặp khi chạy lại nhiều lần
    run_gremlin("g.E().drop(); g.V().drop();")

    loc_path = os.path.join(SCRIPT_DIR, "locations.csv")
    route_path = os.path.join(SCRIPT_DIR, "routes.csv")

    # Nạp 10 đỉnh (locations)
    with open(loc_path, mode="r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name = row["name"].strip()
            district = row["district"].strip()
            loc_type = row["type"].strip()
            q = (
                f"graph.addVertex(T.label, 'location', "
                f"'name', '{name}', 'district', '{district}', 'type', '{loc_type}')"
            )
            run_gremlin(q)

    # Nạp 15 cạnh (routes)
    routes_list = []
    with open(route_path, mode="r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            src = row["source"].strip()
            dst = row["target"].strip()
            dist = float(row["distance"])
            time_val = float(row["time"])
            road_type = row["road_type"].strip()
            routes_list.append((src, dst, dist))

            q = (
                f"v1 = g.V().has('location', 'name', '{src}').next();"
                f"v2 = g.V().has('location', 'name', '{dst}').next();"
                f"v1.addEdge('Route', v2, 'distance', {dist}, 'time', {time_val}, 'road_type', '{road_type}')"
            )
            run_gremlin(q)

    print(" -> Nạp xong 10 địa điểm và 15 tuyến đường lên HugeGraph!")
    return routes_list


def demo_cypher():
    print("[3/5] Đang chạy thử truy vấn Cypher (openCypher) qua REST API...")
    q1 = "MATCH (n:location) RETURN n.name AS dia_diem LIMIT 10"
    nodes = [item["dia_diem"] for item in run_cypher(q1)]

    # Không dùng mũi tên: mỗi tuyến chỉ lưu 1 hướng, bỏ hướng để tìm được cả 2 chiều (giống bothE trong Gremlin)
    q2 = "MATCH (a:location {name: 'BenThanh'})-[:Route]-(b:location) RETURN b.name AS noi_truc_tiep"
    neighbors = [item["noi_truc_tiep"] for item in run_cypher(q2)]

    print(f" -> Cypher lấy danh sách ({len(nodes)} đỉnh): {', '.join(nodes)}")
    print(f" -> Cypher tìm đỉnh nối trực tiếp từ BenThanh: {', '.join(neighbors)}")


def get_vertex_id_map():
    """Lấy ID thực tế của các đỉnh trên HugeGraph để gọi API thuật toán."""
    res = requests.get(
        f"{BASE_URL}/graphs/{GRAPH_NAME}/graph/vertices?label=location",
        timeout=10,
    )
    res.raise_for_status()
    id_to_name = {}
    name_to_id = {}
    for v in res.json()["vertices"]:
        vid = v["id"]
        vname = v["properties"]["name"]
        id_to_name[vid] = vname
        name_to_id[vname] = vid
    return name_to_id, id_to_name


def hugegraph_bfs_and_dijkstra(start_name, end_name):
    print(f"[4/5] Đang chạy thuật toán trên HugeGraph từ '{start_name}' -> '{end_name}'...")
    name_to_id, id_to_name = get_vertex_id_map()
    src_id = json.dumps(name_to_id[start_name])
    dst_id = json.dumps(name_to_id[end_name])

    # 1. BFS (ít trạm nhất - không trọng số)
    bfs_res = requests.get(
        f"{BASE_URL}/graphs/{GRAPH_NAME}/traversers/shortestpath",
        params={"source": src_id, "target": dst_id, "direction": "BOTH", "max_depth": 10},
        timeout=10,
    ).json()
    hg_bfs_path = [id_to_name[vid] for vid in bfs_res.get("path", [])]

    # 2. Dijkstra (ngắn nhất theo trọng số distance)
    dijk_res = requests.get(
        f"{BASE_URL}/graphs/{GRAPH_NAME}/traversers/weightedshortestpath",
        params={
            "source": src_id,
            "target": dst_id,
            "direction": "BOTH",
            "weight": "distance",
            "max_depth": 10,
        },
        timeout=10,
    ).json()
    path_data = dijk_res.get("path", {})
    hg_dijk_path = [id_to_name[vid] for vid in path_data.get("vertices", [])]
    hg_dijk_weight = path_data.get("weight", 0.0)

    return hg_bfs_path, (hg_dijk_weight, hg_dijk_path)


def python_bfs_and_dijkstra(routes, start, end):
    """Cài đặt thuật toán BFS & Dijkstra bằng Python thuần để đối chiếu."""
    graph = collections.defaultdict(list)
    for u, v, w in routes:
        graph[u].append((v, w))
        graph[v].append((u, w))

    # BFS
    queue = collections.deque([[start]])
    visited = {start}
    py_bfs = None
    while queue:
        path = queue.popleft()
        if path[-1] == end:
            py_bfs = path
            break
        for nxt, _ in graph[path[-1]]:
            if nxt not in visited:
                visited.add(nxt)
                queue.append(path + [nxt])

    # Dijkstra
    pq = [(0.0, start, [start])]
    visited_d = set()
    py_dijk = (float("inf"), None)
    while pq:
        dist, node, path = heapq.heappop(pq)
        if node in visited_d:
            continue
        visited_d.add(node)
        if node == end:
            py_dijk = (dist, path)
            break
        for nxt, w in graph[node]:
            if nxt not in visited_d:
                heapq.heappush(pq, (dist + w, nxt, path + [nxt]))

    return py_bfs, py_dijk


if __name__ == "__main__":
    init_schema()
    routes = load_csv_to_hugegraph()
    demo_cypher()

    start_point = "BenThanh"
    end_point = "SuoiTien"

    hg_bfs, (hg_dist, hg_dijk) = hugegraph_bfs_and_dijkstra(start_point, end_point)
    py_bfs, (py_dist, py_dijk) = python_bfs_and_dijkstra(routes, start_point, end_point)

    print("\n" + "=" * 65)
    print(f"[5/5] KẾT QUẢ ĐỐI CHIẾU: {start_point} -> {end_point}")
    print("=" * 65)
    print(f"BFS (HugeGraph)       : {' -> '.join(hg_bfs)} ({len(hg_bfs)} trạm)")
    print(f"BFS (Python thuần)    : {' -> '.join(py_bfs)} ({len(py_bfs)} trạm)")
    print("-" * 65)
    print(f"Dijkstra (HugeGraph)  : {' -> '.join(hg_dijk)} ({hg_dist:.1f} km)")
    print(f"Dijkstra (Python thuần): {' -> '.join(py_dijk)} ({py_dist:.1f} km)")
    print("=" * 65)
