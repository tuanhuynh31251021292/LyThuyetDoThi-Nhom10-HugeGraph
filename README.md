# Đồ án Lý thuyết đồ thị - Nhóm 10 (K51 KHMT - UEH)

**Đề tài:** Tìm hiểu Hệ quản trị CSDL đồ thị Apache HugeGraph và ứng dụng (Mạng lưới giao thông TP.HCM)  
**Giảng viên hướng dẫn:** ThS. Nguyễn An Tê

## Thành viên nhóm
- Huỳnh Xuân Hoàng Tuấn (31251021292) – Trưởng nhóm
- Phạm Nguyễn Hoàng Việt (31251024076)
- Nguyễn Ngọc Như Ý (31251022441)
- Đặng Thị Hoàng Yến (31251023112)

## Bài toán
Đồ thị **vô hướng có trọng số** gồm 10 địa điểm (đỉnh) và 15 tuyến đường (cạnh) ở TP.HCM, mỗi tuyến có khoảng cách (km), thời gian (phút) và loại đường. HugeGraph chỉ lưu cạnh có hướng, nên mỗi tuyến được lưu một cạnh và mọi truy vấn đều **bỏ qua hướng** (`direction=BOTH`, `bothE`, Cypher không mũi tên).

## Cấu trúc mã nguồn
| File | Chức năng |
|---|---|
| `locations.csv` | Dữ liệu 10 đỉnh (địa điểm TP.HCM) |
| `routes.csv` | Dữ liệu 15 cạnh (km, phút, loại đường) |
| `demo_hugegraph.py` | Chạy một lệnh là xong 6 bước: tạo Schema, nạp CSV lên HugeGraph, truy vấn Cypher, BFS / Dijkstra (đối chiếu với Python thuần), các truy vấn cơ bản bằng Gremlin (lọc, bậc của đỉnh, tuyến dài nhất, đếm theo loại đường) và tìm nơi xa nhất bằng BFS/DFS |
| `app_tim_duong.py` | Ứng dụng giao diện (tkinter) tìm đường, gọi HugeGraph qua REST API |
| `web_app.py` | Trang web chạy trên máy (`http://localhost:5000`) tab "Tìm đường" so sánh kết quả HugeGraph với Python thuần, tab "Truy vấn cơ bản" chạy các truy vấn lọc, bậc của đỉnh... và hiện nơi xa nhất, tab "Tự truy vấn" cho tự chọn điều kiện bằng thao tác hoặc tự gõ Gremlin/Cypher (chỉ đọc) |

## Hướng dẫn chạy nhanh (Windows + Docker)

1. Mở **Docker Desktop** (chờ hiện `Engine running`), chạy lần lượt trong PowerShell:

```powershell
docker network create hugegraph-net
docker run -d --name hugegraph-server --network hugegraph-net -p 8080:8080 hugegraph/hugegraph:1.3.0
docker run -d --name hugegraph-hubble --network hugegraph-net -p 8088:8088 hugegraph/hubble:1.5.0
```

2. Cài thư viện và nạp dữ liệu:

```powershell
python -m pip install requests
python demo_hugegraph.py
```

3. Chạy ứng dụng giao diện hoặc trang web (để chung thư mục với `demo_hugegraph.py` và hai file CSV):

```powershell
python app_tim_duong.py
python web_app.py
```

4. Mở **Hubble** tại `localhost:8088` → **Create Graph** (`Graph ID: hugegraph`, `Graph Name: hugegraph`, `Hostname: hugegraph-server`, `Port: 8080`) → vào **Data Analyze** → **Gremlin analysis** và chạy ví dụ:

```groovy
g.E()
g.V().has('location','district','BinhThanh').values('name')
g.V().has('location','name','BenThanh').bothE('Route').count()
```

## Lưu ý
- HugeGraph lưu mặc định trên bộ nhớ tạm: nếu tắt container hoặc khởi động lại máy, chạy lại `python demo_hugegraph.py` để nạp lại dữ liệu.
- Cypher trong HugeGraph chạy qua REST API (`/graphs/hugegraph/cypher`), còn Hubble chỉ có ô nhập Gremlin.
- Khi bật máy lại: `docker start hugegraph-server hugegraph-hubble`.
