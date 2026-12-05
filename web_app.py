"""
WEB TÌM ĐƯỜNG - NHÓM 10 (Apache HugeGraph)
Chạy:  python web_app.py   rồi mở http://localhost:5000
Cần để chung thư mục: demo_hugegraph.py, locations.csv, routes.csv.
Bật HugeGraph (Docker) và chạy demo_hugegraph.py một lần để nạp dữ liệu trước.
Nếu HugeGraph tắt, trang vẫn chạy bằng bản Python thuần và báo rõ trên màn hình.
"""
import collections, csv, heapq, json, os, re, secrets, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

import demo_hugegraph as dh

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 5000

LABEL = {"BenThanh": "Bến Thành", "NhaThoDucBa": "Nhà thờ Đức Bà", "UEH_CoSoA": "UEH cơ sở A",
         "UEH_CoSoB": "UEH cơ sở B", "ThaoCamVien": "Thảo Cầm Viên", "HangXanh": "Hàng Xanh",
         "Landmark81": "Landmark 81", "BenXeMienDong": "BX Miền Đông",
         "ThuDuc_Center": "Thủ Đức Center", "SuoiTien": "Suối Tiên"}
POS = {"UEH_CoSoA": (139, 89), "ThaoCamVien": (302, 77), "Landmark81": (487, 50),
       "ThuDuc_Center": (615, 128), "NhaThoDucBa": (232, 203), "HangXanh": (373, 248),
       "UEH_CoSoB": (60, 293), "BenThanh": (166, 370), "BenXeMienDong": (481, 363),
       "SuoiTien": (640, 324)}


ZONE = {"BenThanh": "z1", "NhaThoDucBa": "z1", "ThaoCamVien": "z1", "UEH_CoSoA": "z1", "UEH_CoSoB": "z1",
        "HangXanh": "z2", "Landmark81": "z2", "BenXeMienDong": "z2", "ThuDuc_Center": "z3", "SuoiTien": "z3"}


DIST = {"Quan1": "Quận 1", "Quan3": "Quận 3", "Quan10": "Quận 10", "BinhThanh": "Bình Thạnh", "ThuDuc": "Thủ Đức"}


def read_csv(name):
    with open(os.path.join(HERE, name), encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


LOCS, ROUTES = read_csv("locations.csv"), read_csv("routes.csv")
NAMES = {r["name"] for r in LOCS}
ADJ, EDGE, ROAD = collections.defaultdict(list), {}, {}
for r in ROUTES:
    a, b, km, mn = r["source"], r["target"], float(r["distance"]), float(r["time"])
    ADJ[a].append((b, km, mn)); ADJ[b].append((a, km, mn))
    EDGE[(a, b)] = EDGE[(b, a)] = (km, mn)
    ROAD[(a, b)] = ROAD[(b, a)] = r["road_type"]


def py_path(mode, s, e):
    """BFS (ít trạm) hoặc Dijkstra (km / phút) viết bằng Python thuần, đồ thị vô hướng."""
    if mode == "bfs":
        q, seen = collections.deque([[s]]), {s}
        while q:
            p = q.popleft()
            if p[-1] == e:
                return p
            for n, _, _ in ADJ[p[-1]]:
                if n not in seen:
                    seen.add(n); q.append(p + [n])
        return None
    i = 1 if mode == "km" else 2
    pq, done = [(0.0, s, [s])], set()
    while pq:
        d, n, p = heapq.heappop(pq)
        if n in done:
            continue
        done.add(n)
        if n == e:
            return p
        for x in ADJ[n]:
            if x[0] not in done:
                heapq.heappush(pq, (d + x[i], x[0], p + [x[0]]))
    return None


def totals(p):
    if not p:
        return None
    pairs = list(zip(p, p[1:]))
    return {"path": p, "stops": len(p), "km": round(sum(EDGE[x][0] for x in pairs), 1),
            "min": round(sum(EDGE[x][1] for x in pairs)),
            "legs": [{"km": EDGE[x][0], "min": round(EDGE[x][1]), "road": ROAD[x]} for x in pairs]}


def hg_path(mode, s, e):
    """Gọi REST API thuật toán của HugeGraph (direction=BOTH vì đồ thị vô hướng)."""
    n2i, i2n = dh.get_vertex_id_map()
    params = {"source": json.dumps(n2i[s]), "target": json.dumps(n2i[e]),
              "direction": "BOTH", "max_depth": 10}
    base = f"{dh.BASE_URL}/graphs/{dh.GRAPH_NAME}/traversers/"
    if mode == "bfs":
        r = requests.get(base + "shortestpath", params=params, timeout=8)
        r.raise_for_status()
        ids = r.json().get("path", [])
    else:
        params["weight"] = "distance" if mode == "km" else "time"
        r = requests.get(base + "weightedshortestpath", params=params, timeout=8)
        r.raise_for_status()
        ids = r.json().get("path", {}).get("vertices", [])
    return [i2n[i] for i in ids]


def solve(mode, s, e):
    py = totals(py_path(mode, s, e))
    out = {"python": py, "hugegraph": None, "status": "offline", "error": None}
    try:
        hg = totals(hg_path(mode, s, e))
    except (requests.RequestException, KeyError, ValueError) as ex:
        out["error"] = f"{type(ex).__name__}: {str(ex)[:160]}"
        return out
    out["hugegraph"] = hg
    cost = {"bfs": "stops", "km": "km", "time": "min"}[mode]
    if not hg:
        out["status"] = "nopath"
    elif py and hg["path"] == py["path"]:
        out["status"] = "same"
    elif py and hg[cost] == py[cost]:
        out["status"] = "equal"
    else:
        out["status"] = "diff"
    return out


def graph_info():
    try:
        online = len(dh.get_vertex_id_map()[0]) > 0
    except Exception:
        online = False
    return {"online": online,
            "nodes": [{"name": r["name"], "label": LABEL.get(r["name"], r["name"]),
                       "x": POS[r["name"]][0], "y": POS[r["name"]][1], "zone": ZONE[r["name"]], "district": DIST.get(r["district"], r["district"]),
                       "district_code": r["district"], "type": r["type"]} for r in LOCS],
            "edges": [{"source": r["source"], "target": r["target"], "km": float(r["distance"]), "road": r["road_type"]}
                      for r in ROUTES]}


def basic_queries(start="BenThanh"):
    """Chạy các truy vấn cơ bản của bước 6/6 trong demo_hugegraph.py và tìm nơi xa nhất."""
    locs, routes = dh._read_csv("locations.csv"), dh._read_csv("routes.csv")
    out = []
    for title, sql, gremlin, expected in dh._basic_queries(locs, routes):
        item = {"title": title, "sql": sql, "gremlin": gremlin, "expected": expected,
                "got": None, "ok": None, "error": None}
        try:
            item["got"] = dh.run_gremlin(gremlin)
            item["ok"] = dh._norm_list(item["got"]) == dh._norm_list(expected)
        except requests.HTTPError as ex:
            detail = ex.response.text.strip()[:160] if ex.response is not None else ""
            item["error"] = f"{ex} {detail}"
        except (requests.RequestException, KeyError, ValueError) as ex:
            item["error"] = f"{type(ex).__name__}: {str(ex)[:120]}"
        out.append(item)
    adj = dh._adjacency(routes)
    lv, km = dh._bfs_levels(adj, start), dh._dijkstra_km(adj, start)
    mx, far = max(lv.values()), max(km, key=km.get)
    return {"queries": out,
            "far": {"start": start, "hops": mx, "bfs": sorted(k for k, v in lv.items() if v == mx),
                    "km_name": far, "km": round(km[far], 1), "dfs": dh._dfs_order(adj, start)}}


TOKEN = secrets.token_urlsafe(16)  # chỉ trang web của chính mình mới gửi được truy vấn
WRITE = re.compile(r"\b(drop|addV|addE|property|remove|clear|schema|system|runtime|exit|create|delete|merge|set|"
                   r"load|import|execute|eval|file|process|thread|java|groovy|class)\b|\bnew\s|sleep\(", re.I)


def run_user_query(lang, text):
    """Chạy truy vấn do người dùng nhập (chỉ cho phép truy vấn đọc)."""
    text = (text or "").strip()
    if lang not in ("gremlin", "cypher") or not text or len(text) > 1000:
        return {"error": "Câu truy vấn trống hoặc quá dài"}
    if WRITE.search(text):
        return {"error": "Chỉ cho phép truy vấn đọc (không dùng drop, addV, property, create, delete...). "
                         "Muốn nạp lại dữ liệu hãy chạy demo_hugegraph.py."}
    t0 = time.time()
    try:
        data = (dh.run_gremlin if lang == "gremlin" else dh.run_cypher)(text)
    except requests.HTTPError as ex:
        detail = ex.response.text.strip()[:200] if ex.response is not None else ""
        hint = " Có thể thuộc tính chưa có chỉ mục: hãy chạy lại demo_hugegraph.py." if "index" in detail.lower() else ""
        return {"error": f"{ex} {detail}{hint}"}
    except (requests.RequestException, KeyError, ValueError) as ex:
        return {"error": f"Không chạy được ({type(ex).__name__}). Hãy bật HugeGraph và chạy demo_hugegraph.py."}
    n = len(data) if isinstance(data, list) else 1
    return {"data": data[:200] if isinstance(data, list) else data, "count": n,
            "ms": round((time.time() - t0) * 1000)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/api/query":
            return self.reply(404, json.dumps({"error": "Không tìm thấy"}))
        if self.headers.get("Host", "").split(":")[0] not in ("localhost", "127.0.0.1") \
                or self.headers.get("X-Token") != TOKEN:
            return self.reply(403, json.dumps({"error": "Không được phép"}))
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(min(n, 4000)) or b"{}")
        except ValueError:
            return self.reply(400, json.dumps({"error": "Dữ liệu không hợp lệ"}))
        self.reply(200, json.dumps(run_user_query(body.get("lang"), body.get("text")), ensure_ascii=False))

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            return self.reply(200, PAGE.replace("__TOKEN__", TOKEN), "text/html; charset=utf-8")
        if u.path == "/api/graph":
            return self.reply(200, json.dumps(graph_info(), ensure_ascii=False))
        if u.path == "/api/path":
            s, e, m = q.get("start"), q.get("end"), q.get("mode")
            if s not in NAMES or e not in NAMES or s == e or m not in ("bfs", "km", "time"):
                return self.reply(400, json.dumps({"error": "Tham số không hợp lệ"}))
            return self.reply(200, json.dumps(solve(m, s, e), ensure_ascii=False))
        if u.path == "/api/queries":
            return self.reply(200, json.dumps(basic_queries(), ensure_ascii=False))
        self.reply(404, json.dumps({"error": "Không tìm thấy"}))


PAGE = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tìm đường TP.HCM trên Apache HugeGraph</title>
<style>
:root{--ink:#2b2150;--mute:#7a6f9b;--card:rgba(255,255,255,.84);--line:#e4dcf7;--map:#fffaf6;--grid:#f3e9f3;--edge:#d9cdf2;--hg:#7c4dff;--py:#ff5a5f;--ok:#0f9a6e;--warn:#c76a00;--bad:#d62f4b;--z1:#ff6fa5;--z2:#1fc29b;--z3:#ffae2b;--g1:#ff5fa2;--g2:#7c4dff;--sh:0 14px 36px rgba(140,100,210,.2)}
@media (prefers-color-scheme:dark){:root{--ink:#f3ecff;--mute:#b3a6d6;--card:rgba(38,28,66,.82);--line:#46386f;--map:#1d1535;--grid:#271d47;--edge:#4e4180;--hg:#a58bff;--py:#ff7b80;--ok:#5fe0b3;--warn:#ffc15c;--bad:#ff8fa3;--z1:#ff86b4;--z2:#43dbb4;--z3:#ffc247;--sh:0 14px 36px rgba(0,0,0,.4)}}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);font:16px/1.55 "Segoe UI Variable Text","Segoe UI","Helvetica Neue",Arial,sans-serif;min-height:100vh;background:radial-gradient(900px 500px at 8% -5%,#ffd3e6 0,transparent 60%),radial-gradient(800px 520px at 95% 0,#d9ccff 0,transparent 60%),radial-gradient(900px 600px at 50% 110%,#c6f5e6 0,transparent 60%),#fdf6ff;background-attachment:fixed}
@media (prefers-color-scheme:dark){body{background:radial-gradient(900px 500px at 8% -5%,#4a1d52 0,transparent 60%),radial-gradient(800px 520px at 95% 0,#2a2275 0,transparent 60%),radial-gradient(900px 600px at 50% 110%,#0f4a45 0,transparent 60%),#150f27;background-attachment:fixed}}
header{padding:32px clamp(16px,4vw,44px) 6px;display:flex;flex-wrap:wrap;gap:12px 28px;align-items:flex-end;justify-content:space-between}
h1{margin:0;font-size:clamp(1.5rem,3.2vw,2.2rem);font-weight:800;letter-spacing:-.025em;line-height:1.15;background:linear-gradient(90deg,var(--g1),var(--g2) 60%,#12b5a0);-webkit-background-clip:text;background-clip:text;color:transparent}
.logo{font-size:1.9rem;margin-right:6px}
.sub{margin:8px 0 0;color:var(--mute);max-width:60ch;font-size:.96rem}
.pill{font-size:.86rem;padding:6px 16px 6px 13px;border-radius:99px;display:inline-flex;align-items:center;gap:8px;background:var(--card);box-shadow:var(--sh);font-weight:600}
.pill::before{content:"";width:9px;height:9px;border-radius:50%;background:currentColor;box-shadow:0 0 0 4px color-mix(in srgb,currentColor 22%,transparent)}
.on{color:var(--ok)}.off{color:var(--warn)}
main{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(300px,1fr);gap:24px;padding:18px clamp(16px,4vw,44px) 48px;align-items:start}
@media(max-width:880px){main{grid-template-columns:1fr}}
aside{display:grid;gap:24px}
.card{background:var(--card);backdrop-filter:blur(10px);border:1.5px solid rgba(255,255,255,.7);border-radius:26px;padding:22px;box-shadow:var(--sh)}
@media (prefers-color-scheme:dark){.card{border-color:rgba(255,255,255,.08)}}
.map{padding:8px 8px 16px}
svg{width:100%;height:auto;display:block;border-radius:20px;background:var(--map)}
.grid{stroke:var(--grid);stroke-width:1.2}
.zone{opacity:.2}.zone.z1{fill:var(--z1)}.zone.z2{fill:var(--z2)}.zone.z3{fill:var(--z3)}
.zt{font-size:14px;font-weight:700}
.edge{stroke:var(--edge);stroke-width:3.5;stroke-linecap:round}
.edge.r-DaiLo{stroke-width:5.5}.edge.r-XaLo{stroke-width:8}
.km{font-size:11px;font-weight:600;fill:var(--mute);text-anchor:middle;paint-order:stroke;stroke:var(--map);stroke-width:5px}
.route{fill:none;stroke-linecap:round;stroke-linejoin:round;pointer-events:none}
.route.hg{stroke:var(--hg);stroke-width:11;stroke-dasharray:1;stroke-dashoffset:1;animation:draw .9s ease-out forwards;filter:drop-shadow(0 0 7px color-mix(in srgb,var(--hg) 60%,transparent))}
.route.py{stroke:var(--py);stroke-width:4;stroke-dasharray:.008 .022}
.route.py.solo{stroke-width:10;stroke-dasharray:1;stroke-dashoffset:1;animation:draw .9s ease-out forwards}
@keyframes draw{to{stroke-dashoffset:0}}
.node{cursor:pointer;outline:none}
.node circle{fill:#fff;stroke-width:5;r:15px;transition:r .15s;filter:drop-shadow(0 3px 4px rgba(60,30,110,.25))}
.node.z1 circle{stroke:var(--z1)}.node.z2 circle{stroke:var(--z2)}.node.z3 circle{stroke:var(--z3)}
.em{font-size:15px;text-anchor:middle;pointer-events:none}
.node .lb{font-size:13px;font-weight:600;fill:var(--ink);text-anchor:middle;paint-order:stroke;stroke:var(--map);stroke-width:5px}
.node.s circle,.node.e circle{r:19px;stroke:var(--hg)}
.node.s .lb,.node.e .lb{font-weight:800}
.node:hover circle{r:17px}.node:focus-visible circle{stroke:var(--py)}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;margin:12px 16px 0;font-size:.88rem;color:var(--mute);font-weight:600}
.legend span{display:inline-flex;align-items:center;gap:7px}.legend b{width:13px;height:13px;border-radius:50%}
.hint{color:var(--mute);font-size:.88rem;margin:6px 16px 0}
label{display:block;font-weight:700;margin:15px 0 6px;font-size:.9rem}label:first-child{margin-top:0}
select,button{width:100%;font:inherit;padding:11px 14px;border-radius:14px;border:2px solid var(--line);background:var(--card);color:var(--ink)}
select:hover{border-color:var(--g2)}
.row{display:flex;gap:10px;align-items:end}.row>div{flex:1}.swap{width:48px;padding:11px 0;cursor:pointer;font-size:1.1rem;border-radius:50%;height:48px;background:linear-gradient(135deg,#ffe0ee,#e6dcff);border:0;color:#5a3fc0}
.info{color:var(--mute);font-size:.86rem;margin:9px 0 0}
#go{margin-top:20px;border:0;border-radius:99px;background:linear-gradient(90deg,var(--g1),var(--g2));color:#fff;font-weight:800;font-size:1.05rem;cursor:pointer;padding:15px;box-shadow:0 10px 22px rgba(124,77,255,.35);transition:transform .15s,box-shadow .15s}
#go:hover{transform:translateY(-2px);box-shadow:0 14px 26px rgba(124,77,255,.42)}#go:active{transform:none}
button:focus-visible,select:focus-visible{outline:3px solid var(--py);outline-offset:2px}
.st{font-weight:800;margin:0 0 12px;font-size:1.02rem}.same,.equal{color:var(--ok)}.diff{color:var(--bad)}.offline,.nopath{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:.93rem;font-variant-numeric:tabular-nums}
th,td{padding:8px 6px;text-align:right;border-bottom:2px dashed var(--line)}th:first-child,td:first-child{text-align:left;color:var(--mute);font-weight:500}
th{font-weight:800}th.h{color:var(--hg)}th.p{color:var(--py)}.big td:nth-child(2){font-weight:800;font-size:1.08rem}
h3{font-size:.98rem;margin:20px 0 10px}
.steps{list-style:none;margin:0 0 0 8px;padding:0 0 0 24px;border-left:4px solid transparent;border-image:linear-gradient(var(--g1),var(--g2)) 1}
.steps li{position:relative;padding:0 0 14px}.steps li:last-child{padding-bottom:0}
.steps li::before{content:"";position:absolute;left:-35px;top:4px;width:14px;height:14px;border-radius:50%;background:#fff;border:4px solid var(--g2)}
.steps li:first-child::before{border-color:var(--g1)}
.steps small{display:block;color:var(--mute);font-size:.84rem}
details{margin-top:12px;font-size:.82rem;color:var(--mute)}
@media(prefers-reduced-motion:reduce){.route.hg,.route.py.solo{animation:none;stroke-dashoffset:0}#go{transition:none}}
.gone{display:none!important}
#free{padding:18px clamp(16px,4vw,44px) 48px;display:grid;gap:20px;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));align-items:start}
#free .wide{grid-column:1/-1}
#free h3{margin:0 0 12px;font-size:1rem}
.frm{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
#free input,#free select,#free textarea{width:100%;font:inherit;padding:10px 12px;border-radius:12px;border:2px solid var(--line);background:var(--card);color:var(--ink)}
#free textarea{font:13px/1.5 Consolas,"Cascadia Mono",monospace;resize:vertical}
#free button.run{width:auto;margin:14px 10px 0 0;padding:10px 24px;border-radius:99px;border:0;background:linear-gradient(90deg,var(--g1),var(--g2));color:#fff;font-weight:800;cursor:pointer}
#free button.smp{width:auto;margin:10px 8px 0 0;padding:4px 12px;border-radius:99px;border:2px solid var(--line);background:var(--card);color:var(--ink);font-size:.82rem;cursor:pointer}
.rt{display:block;overflow:auto;max-height:340px}.rt th,.rt td{text-align:left;padding:6px 12px}
.chips2{display:flex;flex-wrap:wrap;gap:6px}.chips2 span{background:color-mix(in srgb,var(--hg) 14%,transparent);border-radius:99px;padding:3px 12px;font-size:.9rem}
.tabs{display:flex;gap:10px;padding:8px clamp(16px,4vw,44px) 0}
.tabs button{width:auto;margin:0;padding:9px 22px;border-radius:99px;border:2px solid var(--line);background:var(--card);color:var(--ink);font-weight:700;cursor:pointer}
.tabs button[aria-selected=true]{background:linear-gradient(90deg,var(--g1),var(--g2));color:#fff;border-color:transparent}
#qs{padding:18px clamp(16px,4vw,44px) 48px;display:grid;gap:20px;grid-template-columns:repeat(auto-fit,minmax(min(100%,520px),1fr));align-items:start}
.qhead{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;justify-content:space-between}
.qhead p{margin:0;font-weight:800;font-size:1.05rem}
#qs button.again{width:auto;margin:0;padding:9px 20px;border-radius:99px;border:0;background:linear-gradient(90deg,var(--g1),var(--g2));color:#fff;font-weight:700;cursor:pointer}
.qcard h3{margin:0 0 10px;font-size:1rem}
.code{font:13px/1.5 Consolas,"Cascadia Mono",monospace;background:color-mix(in srgb,var(--line) 35%,transparent);padding:8px 10px;border-radius:10px;white-space:pre-wrap;word-break:break-word;margin:4px 0 10px}
.lbl{font-size:.8rem;font-weight:700;color:var(--mute);margin:8px 0 0}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:700px){.cols{grid-template-columns:1fr}}
.res2{max-height:140px;overflow:auto;font-size:.88rem;word-break:break-word}
.bd{display:inline-block;padding:2px 12px;border-radius:99px;font-weight:800;font-size:.84rem;margin-top:10px}
.bd.k{background:color-mix(in srgb,var(--ok) 18%,transparent);color:var(--ok)}.bd.x{background:color-mix(in srgb,var(--bad) 18%,transparent);color:var(--bad)}.bd.e{background:color-mix(in srgb,var(--warn) 18%,transparent);color:var(--warn)}
.dfs{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 0}.dfs span{background:color-mix(in srgb,var(--z2) 16%,transparent);border-radius:99px;padding:2px 10px;font-size:.84rem}
</style></head><body>
<header><div><h1><span class="logo" aria-hidden="true">🗺️</span>Tìm đường 10 địa điểm TP.HCM trên Apache HugeGraph</h1><p class="sub">Hỏi HugeGraph qua REST API, rồi đối chiếu với bản BFS và Dijkstra tự cài bằng Python.</p></div><span id="pill" class="pill off">Đang kiểm tra HugeGraph</span></header>
<nav class="tabs" role="tablist"><button id="t-map" role="tab" aria-selected="true">Tìm đường</button><button id="t-qs" role="tab" aria-selected="false">Truy vấn cơ bản</button><button id="t-free" role="tab" aria-selected="false">Tự truy vấn</button></nav>
<main>
<section class="card map"><svg id="map" viewBox="0 0 700 430" role="img" aria-label="Sơ đồ 10 địa điểm và 15 tuyến đường"></svg>
<div class="legend"><span><b style="background:var(--z1)"></b>Trung tâm (Q.1, Q.3, Q.10)</span><span><b style="background:var(--z2)"></b>Bình Thạnh</span><span><b style="background:var(--z3)"></b>Thủ Đức</span></div>
<p class="hint">Bấm hai địa điểm để chọn điểm đi và điểm đến. Số trên đường là km, nét dày hơn là đại lộ hoặc xa lộ.</p></section>
<aside><section class="card">
<div class="row"><div><label for="s">Điểm đi</label><select id="s"></select></div><button id="sw" class="swap" aria-label="Đổi chiều đi và đến" title="Đổi chiều">⇅</button></div>
<label for="e">Điểm đến</label><select id="e"></select><p id="info" class="info"></p>
<label for="m">Tiêu chí</label>
<select id="m"><option value="bfs">Ít trạm nhất (BFS)</option><option value="km" selected>Ngắn nhất theo km (Dijkstra)</option><option value="time">Nhanh nhất theo phút (Dijkstra)</option></select>
<button id="go">Tìm đường</button></section>
<section id="out" class="card" aria-live="polite" hidden></section></aside>
</main>
<section id="qs" class="gone" aria-live="polite"></section>
<section id="free" class="gone">
<div class="card"><h3>Tạo truy vấn bằng thao tác (không cần gõ lệnh)</h3>
<div class="frm"><select id="k" aria-label="Muốn tìm gì"><option value="loc">Lọc địa điểm</option><option value="route">Lọc tuyến đường</option><option value="deg">Bậc của một địa điểm</option><option value="nb">Địa điểm kề với một địa điểm</option></select>
<select id="p" aria-label="Thuộc tính"></select><select id="o" aria-label="Phép so sánh"><option value="eq">=</option><option value="gt">&gt;</option><option value="gte">&ge;</option><option value="lt">&lt;</option><option value="lte">&le;</option></select>
<select id="vs" aria-label="Giá trị"></select><input id="vn" type="number" step="0.1" value="5" aria-label="Giá trị số"><select id="ln" aria-label="Địa điểm"></select></div>
<div class="lbl">SQL tương đương</div><div class="code" id="gsql"></div><div class="lbl">Gremlin sẽ chạy</div><div class="code" id="ggrem"></div>
<button class="run" id="runb">Chạy truy vấn</button></div>
<div class="card"><h3>Hoặc tự viết câu truy vấn</h3>
<select id="lang" aria-label="Ngôn ngữ"><option value="gremlin">Gremlin</option><option value="cypher">Cypher</option></select>
<textarea id="ta" rows="5" spellcheck="false" aria-label="Câu truy vấn"></textarea>
<button class="smp" data-l="gremlin" data-t="g.V().hasLabel('location').values('name')">Liệt kê địa điểm</button><button class="smp" data-l="gremlin" data-t="g.E().hasLabel('Route').has('distance', gt(3)).count()">Đếm tuyến dài hơn 3 km</button><button class="smp" data-l="cypher" data-t="MATCH (a:location {name:'BenThanh'})-[:Route]-(b:location) RETURN b.name AS ten">Láng giềng Bến Thành (Cypher)</button>
<br><button class="run" id="runt">Chạy</button><p class="info">Chỉ cho phép truy vấn đọc. Muốn nạp lại dữ liệu hãy chạy demo_hugegraph.py.</p></div>
<div class="card wide" id="fres" aria-live="polite" hidden></div></section>
<script>
const $=s=>document.querySelector(s),key=(a,b)=>[a,b].sort().join("|"),NS="http://www.w3.org/2000/svg";
const ROAD={NoiDo:"đường nội đô",DaiLo:"đại lộ",XaLo:"xa lộ"},still=matchMedia("(prefers-reduced-motion:reduce)").matches;
let L={},picked=[],G;
const EMO={BenThanh:"🛍️",NhaThoDucBa:"⛪",UEH_CoSoA:"🎓",UEH_CoSoB:"📚",ThaoCamVien:"🦁",HangXanh:"🚉",Landmark81:"🏙️",BenXeMienDong:"🚌",ThuDuc_Center:"🏢",SuoiTien:"🎢"};
const msg={same:"🎉 Khớp hoàn toàn với bản Python thuần",equal:"✨ Cùng chi phí tối ưu, khác lộ trình (có nhiều đường bằng nhau)",diff:"⚠️ Hai kết quả khác nhau, cần kiểm tra lại",offline:"💤 HugeGraph chưa bật nên đang hiển thị kết quả của bản Python thuần",nopath:"🤔 HugeGraph không tìm thấy đường đi"};
function mark(){document.querySelectorAll(".node").forEach(g=>{g.classList.toggle("s",g.dataset.n===$("#s").value);g.classList.toggle("e",g.dataset.n===$("#e").value)});const a=L[$("#s").value],b=L[$("#e").value];$("#info").textContent=`${a.label} thuộc ${a.district}, ${b.label} thuộc ${b.district}.`}
function clearRoute(){$("#routes").innerHTML="";document.querySelectorAll(".node").forEach(x=>x.classList.remove("in"))}
function route(p,cls){const pl=document.createElementNS(NS,"polyline");pl.setAttribute("class","route "+cls);pl.setAttribute("pathLength","1");pl.setAttribute("points",p.map(n=>`${L[n].x},${L[n].y}`).join(" "));$("#routes").appendChild(pl);p.forEach(n=>document.querySelector(`.node[data-n="${n}"]`).classList.add("in"))}
function car(p){if(still)return;const c=document.createElementNS(NS,"text");c.setAttribute("font-size","24");c.setAttribute("text-anchor","middle");c.setAttribute("dy","8");c.innerHTML=`🛵<animateMotion begin=".9s" dur="${p.length*.9}s" repeatCount="indefinite" path="${p.map((n,i)=>(i?"L":"M")+L[n].x+","+L[n].y).join(" ")}"/>`;$("#routes").appendChild(c)}
const cell=(r,k)=>r?`<td>${r[k]}</td>`:"<td>–</td>";
function panel(r){const main=r.hugegraph||r.python;if(!main)return"";
 const rows=[["Số trạm","stops"],["Quãng đường (km)","km"],["Thời gian (phút)","min"]].map(([t,k])=>`<tr class="${k==="km"?"big":""}"><td>${t}</td>${cell(r.hugegraph,k)}${cell(r.python,k)}</tr>`).join("");
 const steps=main.path.map((n,i)=>{const g=main.legs[i];return `<li><b>${EMO[n]} ${L[n].label}</b>${g?`<small>${g.km} km, ${g.min} phút, ${ROAD[g.road]||g.road}</small>`:""}</li>`}).join("");
 return `<p class="st ${r.status}">${msg[r.status]}</p><table><tr><th></th><th class="h">HugeGraph</th><th class="p">Python thuần</th></tr>${rows}</table><h3>Lộ trình chi tiết</h3><ol class="steps">${steps}</ol>`+(r.error?`<details><summary>Chi tiết kỹ thuật</summary>${r.error}</details>`:"")}
async function init(){
 G=await (await fetch("/api/graph")).json();G.nodes.forEach(n=>L[n.name]=n);
 $("#pill").textContent=G.online?"HugeGraph đang chạy":"HugeGraph tắt, dùng Python thuần";$("#pill").className="pill "+(G.online?"on":"off");
 $("#s").innerHTML=$("#e").innerHTML=G.nodes.map(n=>`<option value="${n.name}">${n.label}</option>`).join("");$("#s").value="BenThanh";$("#e").value="SuoiTien";
 const Z=[["z1",170,225,175,190,20,30,"start","Trung tâm"],["z2",440,215,105,185,385,34,"middle","Bình Thạnh"],["z3",628,226,68,130,640,28,"middle","Thủ Đức"]];
 let h='<defs><pattern id="gp" width="35" height="35" patternUnits="userSpaceOnUse"><path class="grid" d="M35 0H0V35" fill="none"/></pattern></defs><rect width="700" height="430" fill="url(#gp)"/>';
 h+=Z.map(z=>`<ellipse class="zone ${z[0]}" cx="${z[1]}" cy="${z[2]}" rx="${z[3]}" ry="${z[4]}"/><text class="zt ${z[0]}" style="fill:var(--${z[0]})" x="${z[5]}" y="${z[6]}" text-anchor="${z[7]}">${z[8]}</text>`).join("");
 h+=G.edges.map(e=>`<line class="edge r-${e.road}" x1="${L[e.source].x}" y1="${L[e.source].y}" x2="${L[e.target].x}" y2="${L[e.target].y}"/>`).join("");
 h+='<g id="routes"></g>'+G.edges.map(e=>`<text class="km" x="${(L[e.source].x+L[e.target].x)/2}" y="${(L[e.source].y+L[e.target].y)/2+4}">${e.km}</text>`).join("");
 h+=G.nodes.map(n=>`<g class="node ${n.zone}" data-n="${n.name}" tabindex="0" role="button" aria-label="${n.label}"><circle cx="${n.x}" cy="${n.y}" r="15"/><text class="em" x="${n.x}" y="${n.y+5}">${EMO[n.name]}</text><text class="lb" ${n.name==="HangXanh"?`x="${n.x+26}" y="${n.y+5}" style="text-anchor:start"`:`x="${n.x}" y="${n.y+(n.y<160?-26:38)}"`}>${n.label}</text></g>`).join("");
 $("#map").innerHTML=h;
 document.querySelectorAll(".node").forEach(g=>{const pick=()=>{picked.push(g.dataset.n);if(picked.length>2)picked=[g.dataset.n];$("#s").value=picked[0];if(picked[1])$("#e").value=picked[1];mark()};g.onclick=pick;g.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();pick()}}});
 $("#s").onchange=$("#e").onchange=mark;$("#sw").onclick=()=>{const a=$("#s").value;$("#s").value=$("#e").value;$("#e").value=a;mark()};mark();
}
$("#go").onclick=async()=>{
 const s=$("#s").value,e=$("#e").value,out=$("#out");out.hidden=false;
 if(s===e){out.innerHTML='<p class="st diff">Điểm đi và điểm đến đang trùng nhau</p>';return}
 out.textContent="Đang tìm…";clearRoute();
 const r=await (await fetch(`/api/path?start=${s}&end=${e}&mode=${$("#m").value}`)).json();
 if(r.error&&!r.python){out.textContent=r.error;return}
 if(r.python)route(r.python.path,r.hugegraph?"py":"py solo");if(r.hugegraph)route(r.hugegraph.path,"hg");
 car((r.hugegraph||r.python).path);out.innerHTML=panel(r);
};
const esc=x=>String(x).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
const fmt=v=>Array.isArray(v)?v.map(fmt).join("; "):(v&&typeof v==="object")?Object.entries(v).map(([k,x])=>k+": "+x).join(", "):String(v);
let qsLoaded=false;
function tab(t){["map","qs","free"].forEach(x=>{$("#t-"+x).setAttribute("aria-selected",x===t);const el=x==="map"?document.querySelector("main"):$("#"+x);el.classList.toggle("gone",x!==t)});if(t==="qs"&&!qsLoaded)loadQs();if(t==="free")freeInit()}
$("#t-map").onclick=()=>tab("map");$("#t-qs").onclick=()=>tab("qs");$("#t-free").onclick=()=>tab("free");
async function loadQs(){
 const box=$("#qs");box.innerHTML='<p class="qhead"><span>Đang chạy các truy vấn…</span></p>';
 const r=await (await fetch("/api/queries")).json();qsLoaded=true;
 const done=r.queries.filter(q=>q.ok!==null),good=done.filter(q=>q.ok).length;
 const head=`<div class="qhead"><p>${done.length?`Tổng kết: ${good}/${done.length} truy vấn khớp đáp án CSV`:"Chưa kết nối được HugeGraph, hãy bật Docker và chạy demo_hugegraph.py"}</p><button class="again" id="again">Chạy lại</button></div>`;
 const cards=r.queries.map(q=>{const bd=q.error?`<span class="bd e">LỖI</span>`:q.ok?`<span class="bd k">KHỚP</span>`:`<span class="bd x">KHÁC</span>`;
  return `<div class="card qcard"><h3>${esc(q.title)}</h3><div class="lbl">SQL tương đương</div><div class="code">${esc(q.sql)}</div><div class="lbl">Gremlin</div><div class="code">${esc(q.gremlin)}</div><div class="cols"><div><div class="lbl">HugeGraph</div><div class="res2">${q.error?esc(q.error):esc(fmt(q.got))}</div></div><div><div class="lbl">Đáp án đúng (CSV)</div><div class="res2">${esc(fmt(q.expected))}</div></div></div>${bd}</div>`}).join("");
 const f=r.far,far=`<div class="card qcard"><h3>Nơi xa nhất tính từ ${esc(L[f.start]?L[f.start].label:f.start)} (Python thuần)</h3><p>BFS theo số chặng: xa nhất là <b>${f.hops} chặng</b>, gồm ${f.bfs.map(n=>esc(L[n]?L[n].label:n)).join(", ")}.</p><p>Dijkstra theo km: xa nhất là <b>${esc(L[f.km_name]?L[f.km_name].label:f.km_name)}</b> (${f.km} km).</p><div class="lbl">Thứ tự duyệt DFS (kèm độ sâu)</div><div class="dfs">${f.dfs.map(([n,d])=>`<span>${esc(L[n]?L[n].label:n)} (${d})</span>`).join("")}</div><p class="info">Độ sâu DFS không phải số chặng ngắn nhất, vì DFS đi hết một nhánh trước. Muốn biết nơi xa nhất theo số chặng thì dùng BFS.</p></div>`;
 box.innerHTML=head+cards+far;$("#again").onclick=()=>{qsLoaded=false;loadQs()};
}
const TOKEN="__TOKEN__",show=(el,b)=>el.classList.toggle("gone",!b);
const PROPS={loc:[["district","Khu vực","s"],["type","Loại địa điểm","s"],["name","Tên địa điểm","s"]],route:[["road_type","Loại đường","s"],["distance","Khoảng cách (km)","n"],["time","Thời gian (phút)","n"]]};
const SYM={eq:"=",gt:">",gte:">=",lt:"<",lte:"<="};
let freeReady=false;
function freeInit(){if(freeReady)return;freeReady=true;
 $("#ln").innerHTML=G.nodes.map(n=>`<option value="${n.name}">${n.label}</option>`).join("");
 $("#k").onchange=()=>{const k=$("#k").value;$("#p").innerHTML=(PROPS[k]||[]).map(p=>`<option value="${p[0]}">${p[1]}</option>`).join("");refresh()};
 ["p","o","vs","vn","ln"].forEach(i=>$("#"+i).oninput=refresh);
 document.querySelectorAll(".smp").forEach(b=>b.onclick=()=>{$("#lang").value=b.dataset.l;$("#ta").value=b.dataset.t});
 $("#runb").onclick=()=>runQ("gremlin",build().g);$("#runt").onclick=()=>runQ($("#lang").value,$("#ta").value);
 $("#k").onchange()}
function distinct(f){return[...new Set(G.nodes.map(n=>n[f]))]}
function refresh(){const k=$("#k").value,pr=(PROPS[k]||[]).find(p=>p[0]===$("#p").value),num=pr&&pr[2]==="n",lk=k==="loc"||k==="route";
 show($("#p"),lk);show($("#o"),lk&&num);show($("#vn"),lk&&num);show($("#vs"),lk&&!num);show($("#ln"),!lk);
 if(lk&&!num){const vals=pr[0]==="district"?distinct("district_code"):pr[0]==="type"?distinct("type"):pr[0]==="name"?G.nodes.map(n=>n.name):["NoiDo","DaiLo","XaLo"];
  if($("#vs").dataset.p!==pr[0]){$("#vs").innerHTML=vals.map(v=>`<option>${v}</option>`).join("");$("#vs").dataset.p=pr[0]}}
 const b=build();$("#gsql").textContent=b.sql;$("#ggrem").textContent=b.g}
function build(){const k=$("#k").value,p=$("#p").value,o=$("#o").value,n=$("#ln").value,vn=Number($("#vn").value)||0;
 if(k==="loc"){const v=$("#vs").value;return{g:`g.V().hasLabel('location').has('${p}','${v}').values('name')`,sql:`SELECT name FROM location WHERE ${p} = '${v}'`}}
 if(k==="route"){const num=p!=="road_type",v=num?vn:$("#vs").value,c=num?(o==="eq"?`'${p}', ${v}`:`'${p}', ${o}(${v})`):`'${p}','${v}'`;
  return{g:`g.E().hasLabel('Route').has(${c}).project('Tu','Den','Km','Phut','Loai').by(outV().values('name')).by(inV().values('name')).by('distance').by('time').by('road_type')`,sql:`SELECT source, target, distance, time, road_type FROM route WHERE ${p} ${num?SYM[o]:"="} ${num?v:"'"+v+"'"}`}}
 if(k==="deg")return{g:`g.V().has('location','name','${n}').bothE('Route').count()`,sql:`SELECT COUNT(*) FROM route WHERE source = '${n}' OR target = '${n}'`};
 return{g:`g.V().has('location','name','${n}').bothE('Route').otherV().values('name')`,sql:`SELECT (đầu kia của các tuyến có đầu mút là '${n}') FROM route`}}
const isObj=x=>x&&typeof x==="object"&&!Array.isArray(x);
function renderData(d){if(!Array.isArray(d))d=[d];if(!d.length)return"<p>Không có kết quả.</p>";
 if(d.every(isObj)){const cols=[...new Set(d.flatMap(Object.keys))];return`<table class="rt"><tr>${cols.map(c=>`<th>${esc(c)}</th>`).join("")}</tr>${d.map(r=>`<tr>${cols.map(c=>`<td>${esc(fmt(r[c]===undefined?"":r[c]))}</td>`).join("")}</tr>`).join("")}</table>`}
 return`<div class="chips2">${d.map(x=>`<span>${esc(fmt(x))}</span>`).join("")}</div>`}
async function runQ(lang,text){const box=$("#fres");box.hidden=false;box.textContent="Đang chạy…";
 let r;try{r=await (await fetch("/api/query",{method:"POST",headers:{"Content-Type":"application/json","X-Token":TOKEN},body:JSON.stringify({lang,text})})).json()}catch(e){box.textContent="Không kết nối được máy chủ của trang web.";return}
 box.innerHTML=r.error?`<p class="st diff">${esc(r.error)}</p>`:`<p class="st same">${r.count} kết quả, ${r.ms} ms</p>${renderData(r.data)}`}
init();
</script></body></html>"""


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Web đang chạy tại {url}  (bấm Ctrl+C để tắt)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã tắt.")


if __name__ == "__main__":
    main()
