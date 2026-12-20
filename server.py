"""Serve live investigations and a separate read-only archive on loopback."""
import argparse
import getpass
import json
import os
import sys
import threading
import warnings
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from engine import PLAYABLE, ROOT, catalog, open_replay
from model import Client, BudgetError, ModelError, MAX_CAP

ASSETS = {"/web/"+n: ROOT/"web"/n for n in ("index.html","style.css","app.js","art.svg")}
ASSETS.update({"/design/"+n+".png": ROOT/"design"/(n+".png")
               for n in ("baker-street","study","court","square","bank","hall","station","moor",
                         "gallery","mire","merripit","vault","coombe")})
ASSETS["/"]=ASSETS["/web/index.html"]
ASSETS["/web/"]=ASSETS["/"]
ASSETS["/favicon.ico"]=ASSETS["/web/art.svg"]


class ModelProgress:
    """Expose only a generic stage during model calls, even for parallel agents."""
    def __init__(self, ask):
        self.ask = ask
        self.lock = threading.Lock()
        self.active = {}

    def __call__(self, prompt, packet, tag, **options):
        # Broker tags end in /turn.role.task.attempt/retry. Never return the tag.
        task = tag.rsplit("/", 2)[-2].split(".")[-2]
        if task in {"audit", "alignment", "repair", "account", "question", "revise"}:
            label = "正在核对信息"
        elif task in {"speak", "letter"}:
            label = "角色正在组织措辞"
        elif task in {"floor", "interpret", "reflect", "offer", "narrator"}:
            label = "正在推进场景"
        else:
            label = "角色正在决定行动"
        token = object()
        with self.lock:
            self.active[token] = label
        try:
            return self.ask(prompt, packet, tag, **options)
        finally:
            with self.lock:
                del self.active[token]

    def stage(self):
        with self.lock:
            return next(reversed(self.active.values()), "")


def public_view(g):
    """A tape remains read-only even when its last model response is consumed."""
    view = g.view()
    if not g.tape_end:
        return view
    ended = g.done or g.turns >= g.tape_end
    view.update(replay=True, done=ended, canReplay=False, choices=[], mail=[],
                tapeLength=g.tape_end, turn=g.turns)
    if ended and not g.done:
        view["outcome"] = "录制结束，调查尚未结束"
        # Old recordings can be extended by research scripts, never by this player.
        if view["story"][-1]["kind"] == "hint" and "接手" in view["story"][-1]["text"]:
            view["story"].pop()
    return view


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,port,ask=None,playback="showcase"):
        self.sessions={}
        self.guard=threading.Lock()
        self.ask=ask
        self.playback=playback
        self.catalog=catalog()
        super().__init__(("127.0.0.1",port),Handler)

    def create(self,k,recording=None):
        if not isinstance(k,str) or not any(case["id"] == k for case in self.catalog):
            raise ValueError("没有这份委托。")
        if recording is None:
            recording = self.ask is None
        if not isinstance(recording, bool):
            raise ValueError("请选择实时调查或历史回放。")
        playback = {"league": "stage04", "hound": "stage06", "students": "return1"}.get(k) if (
            self.playback == "showcase") else self.playback
        if recording:
            g = open_replay(k, playback)
        else:
            if self.ask is None:
                raise ValueError("当前只提供历史回放。请配置百炼密钥后重新启动实时调查。")
            from live import LiveGame
            g = LiveGame(k, ask=ModelProgress(self.ask), tag="demo", strict=True)
            g.playback = playback
        with self.guard:
            if len(self.sessions)>=40:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[g.id]=(g,threading.Lock())
        return public_view(g)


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
                    return self.emit(self.server.create(data.get("case"),data.get("replay")))
            else:
                data={"id":parse_qs(url.query).get("id",[""])[0]}
            if path not in (("/api/step",) if post else ("/api/state", "/api/progress")):
                return self.emit({"error":"未找到这一页。"},404)
            pair=self.server.sessions.get(str(data.get("id","")))
            if not pair:
                return self.emit({"error":"这份进度已经失效，请重新开卷。"},404)
            g,lock=pair
            if path == "/api/progress":
                # Read the small per-session indicator without waiting for the turn lock.
                client = g.broker.client
                return self.emit({"stage": client.stage() if isinstance(client, ModelProgress) else ""})
            with lock:
                if post:
                    if data.get("rev")!=g.rev:
                        return self.emit({"error":"案卷已有变化，请刷新同步。"},409)
                    action,text=data.get("action",""),data.get("text","")
                    if g.tape_end and (not g.replaying or action != "auto" or text):
                        raise ValueError("历史回放仅供观看。")
                    if not isinstance(action,str) or not isinstance(text,str) or (action and text) or (
                        action not in {"","auto","hint"} and not any(x["id"] == action for x in g.view()["choices"])):
                        raise ValueError("请重新选择动作。")
                    g.step(action,text)
                self.emit(public_view(g))
        except (json.JSONDecodeError,UnicodeError):
            self.emit({"error":"请提交有效的文字。"},400)
        except ValueError as e:
            self.emit({"error":str(e)},400)
        except BudgetError:
            self.emit({"error":"本项目的累计模型预算已用尽。本步未提交，仍可查阅案卷。"},429)
        except ModelError as error:
            reason = str(error)
            if reason.startswith(("http_401", "http_403")):
                message = "在线模型拒绝访问。请检查百炼密钥和模型权限。"
            elif reason.startswith("http_400_data_inspection_failed"):
                message = "模型服务未接受本次内容。可换个说法或改选另一项行动。"
            elif reason.startswith(("network", "http_")):
                message = "在线模型暂时无法响应，请检查连接后重试。"
            else:
                message = "在线模型返回的结果未通过校验，请重试。"
            self.emit({"error":message + " 本步未提交。"},503)


def choose_client(opt):
    if opt.offline:
        return None
    key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if not key and sys.stdin.isatty():
        print("实时调查会将角色可见的案情与对话发送至百炼并按量计费。")
        with warnings.catch_warnings():
            # Do not allow getpass to echo credentials in unsupported terminals.
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                empty = "退出" if opt.online else "仅观看录制"
                key = getpass.getpass(f"百炼 API Key（隐藏输入，直接回车{empty}）> ").strip()
            except (EOFError, getpass.GetPassWarning):
                key = ""
    if not key:
        if opt.online:
            raise ValueError("实时调查需要百炼密钥。请设置 DASHSCOPE_API_KEY 后重试。")
        return None
    if not 0 < opt.cap <= MAX_CAP:
        raise ValueError(f"项目累计预算应大于 0 且不超过 {MAX_CAP:g} 元。")
    return Client(opt.cap, key=key, thinking="live")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--open",action="store_true")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true", help="要求实时模型连接")
    mode.add_argument("--offline", action="store_true", help="只播放历史录制，忽略环境变量中的密钥")
    parser.add_argument("--playback", choices=(*PLAYABLE, "showcase"), default="showcase")
    parser.add_argument("--cap",type=float,default=45,help="项目累计模型预算（人民币）")
    opt=parser.parse_args()
    try:
        ask=choose_client(opt)
    except ValueError as error:
        parser.error(str(error))
    with Server(opt.port,ask,opt.playback) as srv:
        address=f"http://127.0.0.1:{srv.server_port}/"
        print("BakerWorld",address,"Qwen 实时调查" if ask else "只读历史回放",flush=True)
        if opt.open:
            webbrowser.open(address)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
