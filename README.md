# Đồ án Lý thuyết đồ thị - Nhóm 10 (K51 KHMT - UEH)

**Đề tài:** Tìm hiểu Hệ quản trị CSDL đồ thị Apache HugeGraph và ứng dụng (Mạng lưới giao thông TP.HCM)  
**Giảng viên hướng dẫn:** ThS. Nguyễn An Tê

## Thành viên nhóm
- Huỳnh Xuân Hoàng Tuấn (31251021292) – Trưởng nhóm
- Phạm Nguyễn Hoàng Việt (31251024076)
- Nguyễn Ngọc Như Ý (31251022441)
- Đặng Thị Hoàng Yến (31251023112)

## Cấu trúc mã nguồn
- `locations.csv`: Dữ liệu 10 đỉnh (địa điểm TP.HCM)
- `routes.csv`: Dữ liệu 15 cạnh (tuyến đường kèm khoảng cách `km`, thời gian `phút`, loại đường)
- `demo_hugegraph.py`: Script Python tạo Schema, nạp CSV lên HugeGraph, demo truy vấn Cypher và đối chiếu thuật toán BFS / Dijkstra giữa HugeGraph với Python thuần

## Hướng dẫn chạy nhanh (Windows + Docker)

1. Mở **Docker Desktop** (chờ hiện `Engine running`), chạy lần lượt trong PowerShell:

```powershell
docker network create hugegraph-net
docker run -d --name hugegraph-server --network hugegraph-net -p 8080:8080 hugegraph/hugegraph:1.3.0
docker run -d --name hugegraph-hubble --network hugegraph-net -p 8088:8088 hugegraph/hubble:1.5.0
```

2. Cài thư viện và chạy mã nguồn:

```powershell
python -m pip install requests
python demo_hugegraph.py
```

3. Mở giao diện trực quan Hubble tại `localhost:8088` → **Create Graph** (`Graph ID: hugegraph`, `Graph Name: hugegraph`, `Hostname: hugegraph-server`, `Port: 8080`) → chạy lệnh `g.E()` trong mục **Data Analyze**.
