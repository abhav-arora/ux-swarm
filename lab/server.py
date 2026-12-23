"""Loopback-only dashboard. A single job runs at a time."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import webbrowser
import threading
from urllib.parse import urlsplit

from .discovery import normalize_target, start_url
from .preferences import Preferences
from .provider import Denied
from .report import IMAGE, ID, bundle, history, page
from .runner import run, OUTPUT

lock = threading.Lock()
job = {}
preferences = Preferences(OUTPUT.parent/".swarm")


def launch(settings,client):
    def update(run_id, phase):
        job.update(run_id=run_id,phase=phase)
    try:
        asyncio.run(run(settings,root=OUTPUT,on_progress=update,client=client))
    except Exception:
        job.update(phase="Error")
    finally:
        lock.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data, mime="application/json", status=200):
        if mime == "application/json":
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def same_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.same_host():
            return self.send({},status=403)
        path = urlsplit(self.path).path
        if path == "/":
            return self.send(page().encode(),"text/html; charset=utf-8")
        if path == "/api/history":
            return self.send(dict(items=history(OUTPUT),job=job.copy(),busy=lock.locked()))
        if path == "/api/settings":
            return self.send(preferences.public())
        parts = path.strip("/").split("/",2)
        if len(parts) >= 2 and parts[0] == "run" and ID.fullmatch(parts[1]):
            folder = OUTPUT/parts[1]
            try:
                if len(parts) == 2:
                    return self.send(bundle(folder))
                if parts[2]=="report.html":
                    return self.send((folder/"report.html").read_bytes(),"text/html; charset=utf-8")
                if IMAGE.fullmatch(parts[2]) and not (folder/parts[2]).is_symlink():
                    return self.send((folder/parts[2]).read_bytes(),"image/png")
            except (OSError,ValueError):
                pass
        self.send({},status=404)

    def do_POST(self):
        actions = {"/api/settings":preferences.update,"/api/settings/forget":preferences.forget,
                   "/api/settings/check":preferences.check}
        if ((self.path != "/api/run" and self.path not in actions) or not self.same_host() or
                self.headers.get("Origin") != "http://"+self.headers.get("Host","") or
                self.headers.get("Content-Type") != "application/json"):
            return self.send({},status=403)
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0 < size <= 8192:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data,dict):
                raise ValueError
            if self.path in actions:
                return self.send(actions[self.path](data))
            data["target"] = normalize_target(data.get("target"))
            if data["target"] not in ("fixture","broken") and urlsplit(data["target"]).port == self.server.server_port and urlsplit(data["target"]).hostname in ("127.0.0.1","localhost","::1"):
                raise Denied("Choose a website other than this dashboard.")
            settings,client = preferences.prepare(data)
            start_url(settings)
        except Denied as exc:
            return self.send({"error":str(exc)},status=400)
        except OSError:
            return self.send({"error":"Unable to access local settings. Check folder permissions."},status=500)
        except (TypeError, ValueError):
            message = ("Use a public HTTP(S) page without credentials, sensitive parameters or destructive actions."
                       if self.path=="/api/run" else "Check your model, budget and session limits.")
            return self.send({"error":message},status=400)
        if not lock.acquire(blocking=False):
            return self.send({"error":"A run is already active."},status=409)
        job.clear()
        job.update(phase="Preparing Chrome",target=settings.target)
        threading.Thread(target=launch,args=(settings,client),daemon=True).start()
        self.send({"accepted":True},status=202)


def serve(port=8721, open_browser=False):
    OUTPUT.mkdir(exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1",port),Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"UX Swarm dashboard on {url}",flush=True)
        if open_browser:
            chrome = Path(os.getenv("ProgramFiles", "C:/Program Files"))/"Google/Chrome/Application/chrome.exe"
            if chrome.is_file():
                subprocess.Popen([str(chrome),url])
            else:
                webbrowser.open(url)
        server.serve_forever()
