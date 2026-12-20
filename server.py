"""Local-only BakerWorld demo. No user data is sent anywhere unless --online is supplied."""
import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from engine import KERNELS, PLAYABLE, ROOT, catalog
from play import PlayerGame, player_replay
from model import Client, BudgetError, ModelError

ASSETS = {"/web/"+n: ROOT/"web"/n for n in ("index.html","style.css","app.js","art.svg")}
ASSETS.update({"/design/"+n+".png": ROOT/"design"/(n+".png")
               for n in ("baker-street","study","court","square","bank","hall","station","moor",
                         "gallery","mire","merripit","vault","coombe")})
ASSETS["/"]=ASSETS["/web/index.html"]
ASSETS["/web/"]=ASSETS["/"]
ASSETS["/favicon.ico"]=ASSETS["/web/art.svg"]


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,port,ask=None,playback="trial03",kernel="current"):
        self.sessions={}
        self.guard=threading.Lock()
        self.ask=ask
        self.playback=playback
        self.kernel=kernel
        self.catalog=catalog()
        super().__init__(("127.0.0.1",port),Handler)

    def create(self,k,recording=False):
        playback = {"league": "stage04", "hound": "stage06", "students": "return1"}.get(k) if (
            self.playback == "showcase" and isinstance(k, str)) else self.playback
        g=(player_replay(k, playback) if recording else
           PlayerGame(k, ask=self.ask, tag="demo", strict=bool(self.ask), playback=playback, kernel=self.kernel))
        with self.guard:
            if len(self.sessions)>=40:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[g.id]=(g,threading.Lock())
        return g.view()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def emit(self,body,code=200,mime="application/json; charset=utf-8"):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","private, max-age=3600" if mime.startswith("image/") else "no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
            pass

    def do_GET(self):
        self.handle_request(False)

    def do_POST(self):
        self.handle_request(True)

    def handle_request(self,post):
        url=urlsplit(self.path)
        path=url.path
        port=self.server.server_port
        host=self.headers.get("Host","")
        if host not in (f"127.0.0.1:{port}",f"localhost:{port}") or (
                self.headers.get("Origin","http://"+host)!="http://"+host):
            return self.emit({"error":"仅限本机浏览。"},403)
        if not post:
            if path in ASSETS and ASSETS[path].is_file():
                p=ASSETS[path]
                mime={".svg":"image/svg+xml",".js":"text/javascript",".css":"text/css",
                      ".png":"image/png",".html":"text/html; charset=utf-8"}[p.suffix]
                return self.emit(p.read_bytes(),200,mime)
            if path=="/api/cases":
                return self.emit(dict(cases=self.server.catalog,online=bool(self.server.ask)))
        try:
            if post:
                n=int(self.headers.get("Content-Length",0))
                if self.headers.get_content_type()!="application/json" or not 0<n<=4096:
                    raise ValueError("无效请求。")
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict):
                    raise ValueError("请输入动作。")
                if path=="/api/start":
                    return self.emit(self.server.create(data.get("case"),data.get("replay") is True))
            else:
                data={"id":parse_qs(url.query).get("id",[""])[0]}
            if path!=("/api/step" if post else "/api/state"):
                return self.emit({"error":"未找到这一页。"},404)
            pair=self.server.sessions.get(str(data.get("id","")))
            if not pair:
                return self.emit({"error":"这份进度已经失效，请重新开卷。"},404)
            g,lock=pair
            with lock:
                if post:
                    if data.get("rev")!=g.rev:
                        return self.emit({"error":"案卷已有变化，请刷新同步。"},409)
                    action,text=data.get("action",""),data.get("text","")
                    if not isinstance(action,str) or not isinstance(text,str) or (action and text) or (
                        action and action not in {"auto","hint",*(x["id"] for x in g.view()["choices"])}):
                        raise ValueError("请重新选择动作。")
                    g.step(action,text)
                self.emit(g.view())
        except (json.JSONDecodeError,UnicodeError):
            self.emit({"error":"请提交有效的文字。"},400)
        except ValueError as e:
            self.emit({"error":str(e)},400)
        except BudgetError:
            self.emit({"error":"模型预算已用尽，请用离线模式重新启动。"},429)
        except ModelError:
            self.emit({"error":"在线模型暂时无法响应，请检查连接或密钥。"},503)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--open",action="store_true")
    parser.add_argument("--online",action="store_true")
    parser.add_argument("--playback", choices=(*PLAYABLE, "showcase"), default="showcase")
    parser.add_argument("--kernel", choices=KERNELS, default="current", help="新局的在线策略，录制始终按原版本播放")
    parser.add_argument("--cap",type=float,default=10)
    opt=parser.parse_args()
    ask=Client(opt.cap) if opt.online else None
    with Server(opt.port,ask,opt.playback,opt.kernel) as srv:
        address=f"http://127.0.0.1:{srv.server_port}/"
        print("BakerWorld",address,"online" if ask else "offline",flush=True)
        if opt.open:
            webbrowser.open(address)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
