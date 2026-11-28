"""Webový server (port 8080): servíruje site/ a každé 2 hodiny aktualizuje data/races.json.
Admin API (jen pro ladění): POST /api/login, POST /api/refresh, GET /api/status."""
import functools, hmac, http.server, json, os, secrets, subprocess, sys, threading, time
import urllib.parse, urllib.request
from datetime import datetime

if os.environ.get("TZ") and hasattr(time, "tzset"):
    time.tzset()
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8080"))
EVERY = float(os.environ.get("UPDATE_EVERY_HOURS", "2")) * 3600
SITE = os.environ.get("SITE_DIR", os.path.join(HERE, "site"))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin")
os.makedirs(os.path.join(SITE, "data"), exist_ok=True)
TOKENS, STATE = set(), {"last": "", "running": False, "log": ""}
LOCK = threading.Lock()


def update():
    if not LOCK.acquire(blocking=False):
        return
    STATE["running"] = True
    logf = os.path.join(os.environ.get("DATA_DIR", os.path.join(HERE, "data")), "update.log")
    print(datetime.now().isoformat(timespec="seconds"), "– aktualizace dat", flush=True)
    lines = []
    try:
        with open(logf, "w", encoding="utf-8") as f:
            f.write(datetime.now().isoformat(timespec="seconds") + " – start aktualizace\n")
            p = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "atletika_tool.py")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for ln in p.stdout:
                lines.append(ln.rstrip())
                f.write(ln); f.flush()
                print(ln.rstrip(), flush=True)
            p.wait()
            f.write("konec, kód %s\n" % p.returncode)
    except Exception as e:
        lines.append("Chyba aktualizace: %s" % e)
        print(lines[-1], flush=True)
    STATE["log"] = "\n".join(lines)[-3000:]
    STATE["last"] = datetime.now().isoformat(timespec="seconds")
    STATE["running"] = False
    LOCK.release()


def loop():
    while True:
        update()
        time.sleep(EVERY)


class Srv(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):  # přerušená spojení prohlížeče nejsou chyba
        if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
            super().handle_error(request, client_address)


class H(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        p = self.path.split("?")[0]
        if p.endswith((".json", ".html", ".js", ".webmanifest")) or p == "/":
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        try:
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except Exception:
            return {}

    def _auth(self):
        return self.headers.get("X-Admin-Token", "") in TOKENS


    def _proxy(self, method):
        """Průchozí přenos jen pro online.atletika.cz (výsledky a oddíly pro záložku Kluby v prohlížeči)."""
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        url = (q.get("u") or [""])[0]
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or u.hostname != "online.atletika.cz":
            return self._json(400, {"error": "adresa není povolená"})
        data = None
        if method == "POST":
            data = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100000))
        req = urllib.request.Request(url, data=data, method=method, headers={
            "User-Agent": "Mozilla/5.0 (atletika-app; osobni pouziti)",
            **({"Content-Type": "application/x-www-form-urlencoded"} if data is not None else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                code = r.status
        except urllib.error.HTTPError as e:
            return self._json(e.code, {"error": "HTTP %s" % e.code})
        except Exception as e:
            return self._json(502, {"error": str(e)})
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/proxy"):
            return self._proxy("GET")
        if self.path.startswith("/api/status"):
            if not self._auth():
                return self._json(401, {"error": "nepřihlášen"})
            return self._json(200, {**STATE, "every_h": EVERY / 3600})
        super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/proxy"):
            return self._proxy("POST")
        if self.path.startswith("/api/login"):
            b = self._body()
            ok = hmac.compare_digest(str(b.get("u", "")), ADMIN_USER) & hmac.compare_digest(str(b.get("p", "")), ADMIN_PASS)
            if not ok:
                return self._json(401, {"error": "špatné jméno nebo heslo"})
            t = secrets.token_hex(16)
            TOKENS.add(t)
            return self._json(200, {"token": t})
        if self.path.startswith("/api/refresh"):
            if not self._auth():
                return self._json(401, {"error": "nepřihlášen"})
            threading.Thread(target=update, daemon=True).start()
            return self._json(200, {"started": True})
        self._json(404, {"error": "nenalezeno"})

    def log_message(self, *a):
        pass


threading.Thread(target=loop, daemon=True).start()
with Srv(("", PORT), functools.partial(H, directory=SITE)) as srv:
    print("Server běží na portu", PORT, flush=True)
    srv.serve_forever()
