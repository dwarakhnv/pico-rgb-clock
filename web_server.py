# web_server.py - small asyncio HTTP server with two personalities:
#   phones on the setup network (192.168.4.x) -> WiFi page (captive portal)
#   everyone on your home WiFi                -> clock control panel
# The control panel is www/index.html, which talks to the /api/* addresses.

import asyncio
import json
import os
import config
import naming
import timekeeping
import wifi_manager
from display import PATTERNS

PORTAL_PREFIX = wifi_manager.AP_IP.rsplit(".", 1)[0] + "."
CONTROL_PAGE = "www/index.html"

CSS = """<style>
body{font-family:system-ui,sans-serif;background:#111;color:#eee;margin:0;padding:16px;max-width:520px;margin:auto}
h1{font-size:1.4em}
section{background:#1e1e1e;border-radius:10px;padding:14px;margin:12px 0}
label{display:block;margin:8px 0 4px}
input,select,button{font-size:1em;padding:8px;border-radius:6px;border:1px solid #444;background:#2a2a2a;color:#eee;box-sizing:border-box}
input,select{width:100%}
button{background:#2563eb;border:0;cursor:pointer}
a{color:#93c5fd}
</style>"""


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _unquote(s):
    s = s.replace("+", " ")
    if "%" not in s:
        return s
    parts = s.split("%")
    out = bytearray(parts[0].encode())
    for p in parts[1:]:
        try:
            out.append(int(p[:2], 16))
            out.extend(p[2:].encode())
        except ValueError:
            out.extend(("%" + p).encode())
    return bytes(out).decode()


def _parse_form(body):
    form = {}
    for pair in body.split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            form[_unquote(k)] = _unquote(v)
    return form


def _page(title, body):
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>%s</title>%s</head><body><h1>%s</h1>%s</body></html>"
            % (title, CSS, title, body))


# ---------------------------------------------------------------- setup mode
def setup_page(networks):
    opts = "".join("<option>%s</option>" % _esc(n) for n in networks)
    return _page("RGB Clock - WiFi setup", """
<section><form method='post' action='/wifi'>
<label>Network</label>
<select name='ssid_sel'><option value=''>-- choose --</option>%s</select>
<label>...or type the network name</label>
<input type='text' name='ssid' autocapitalize='none'>
<label>Password</label>
<input type='password' name='password'>
<p><button>Save &amp; connect</button></p>
</form></section>
<p>After saving, the clock joins your WiFi. It shows <b>IP</b> and then the last
number of its address, e.g. <b>42</b> &rarr; open http://&lt;your network&gt;.42
(or try http://%s.local).</p>""" % (opts, naming.host()))


def done_page(ssid):
    return _page("Saved", "<section><p>Connecting to <b>%s</b>. Watch the clock: "
                 "it shows its address when it has joined. If it doesn't within "
                 "half a minute, <a href='/setup'>check the password and try again</a>."
                 "</p></section>" % _esc(ssid))


# ---------------------------------------------------------------- server
class WebServer:
    def __init__(self, app, wifi):
        self.app = app
        self.wifi = wifi

    async def start(self, port=80):
        await asyncio.start_server(self._handle, "0.0.0.0", port, backlog=4)
        print("HTTP server on port", port)

    async def _send(self, w, status, body="", ctype="text/html; charset=utf-8", headers=""):
        if isinstance(body, str):
            body = body.encode()
        head = ("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
                "Cache-Control: no-store\r\nConnection: close\r\n%s\r\n"
                % (status, ctype, len(body), headers))
        w.write(head.encode())
        w.write(body)
        await w.drain()

    async def _json(self, w, obj, status="200 OK"):
        await self._send(w, status, json.dumps(obj), "application/json")

    async def _file(self, w, path):
        try:
            size = os.stat(path)[6]
        except OSError:
            await self._send(w, "404 Not Found", "missing " + path, "text/plain")
            return
        w.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                 "Content-Length: %d\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n"
                 % size).encode())
        buf = bytearray(1024)
        with open(path, "rb") as f:
            while True:
                n = f.readinto(buf)
                if not n:
                    break
                w.write(buf[:n])
                await w.drain()

    async def _redirect(self, w, location="/"):
        await self._send(w, "303 See Other", "", headers="Location: %s\r\n" % location)

    async def _handle(self, r, w):
        try:
            line = await r.readline()
            if not line:
                return
            parts = line.decode().split(" ")
            if len(parts) < 2:
                return
            method, path = parts[0], parts[1].split("?", 1)[0]
            length = 0
            while True:
                h = await r.readline()
                if not h or h == b"\r\n":
                    break
                hl = h.lower()
                if hl.startswith(b"content-length:"):
                    length = int(h[15:].decode().strip())
            form = {}
            raw = ""
            if method == "POST" and 0 < length < 8192:
                raw = (await r.readexactly(length)).decode()
                if not path.startswith("/api/"):
                    form = _parse_form(raw)
            try:
                # (only while that network is on: home networks may use 192.168.4.x as well)
                portal = self.wifi.ap_on and \
                    w.get_extra_info("peername")[0].startswith(PORTAL_PREFIX)
            except Exception:
                portal = False
            if portal:
                self.wifi.portal_activity()
            if portal or path in ("/setup", "/wifi"):
                await self._route_setup(w, method, path, form)
            else:
                await self._route_control(w, method, path, form, raw)
        except Exception as e:
            print("HTTP error:", repr(e))
            try:
                # Tell the caller what went wrong instead of just hanging up.
                await self._send(w, "500 Internal Server Error",
                                 json.dumps({"error": repr(e)}), "application/json")
            except Exception:
                pass
        finally:
            try:
                w.close()
                await w.wait_closed()
            except Exception:
                pass

    async def _route_setup(self, w, method, path, f):
        if method == "POST" and path == "/wifi":
            ssid = f.get("ssid", "").strip() or f.get("ssid_sel", "")
            if not ssid:
                await self._redirect(w)
                return
            await self._send(w, "200 OK", done_page(ssid))
            await asyncio.sleep(1)          # the page first, then the radio is busy
            self.wifi.submit(ssid, f.get("password", ""))
        elif path in ("/", "/setup"):
            nets = self.wifi.networks or self.wifi.scan()
            await self._send(w, "200 OK", setup_page(nets))
        else:
            # Any other URL (phone captive-portal checks etc.) -> setup page.
            await self._redirect(w, "http://192.168.4.1/")

    async def _route_control(self, w, method, path, f, raw=""):
        if path.startswith("/api/"):
            body = None
            if method == "POST":
                try:
                    body = json.loads(raw)
                except ValueError:
                    pass
                if not isinstance(body, dict):
                    await self._json(w, {"error": "bad request"}, "400 Bad Request")
                    return
            await self._api(w, path[5:], body)
        elif method == "GET" and path == "/":
            await self._file(w, CONTROL_PAGE)
        else:
            await self._send(w, "404 Not Found", "Not found", "text/plain")

    async def _api(self, w, ep, body):
        """body is None for a GET. A POST answers with the new state."""
        app = self.app
        err = None
        if body is None:
            if ep == "state":
                await self._json(w, app.state_dict())
            elif ep == "info":              # what never changes, read once
                await self._json(w, {
                    "patterns": [[k, label] for k, label, _f in PATTERNS],
                    "timezones": [[t[0], t[1]] for t in timekeeping.TIMEZONES],
                    "layout": app.display.layout.describe_json()})
            else:
                await self._json(w, {"error": "unknown address"}, "404 Not Found")
            return
        if ep == "set":
            app.update(body)
        elif ep == "options":
            app.set_options(body)
        elif ep == "favorites":
            err = app.favorite(body)
        elif ep == "night":
            app.set_night(body)
        elif ep == "cycle":
            err = app.set_cycle(body)
        elif ep == "mode":
            app.set_mode(body.get("mode"))
        elif ep == "timer":
            app.timer_action(body)
        elif ep == "stopwatch":
            app.stopwatch_action(body)
        elif ep == "playground":
            app.set_paint(body.get("paint") or {})
        elif ep == "update" and app.updater:
            app.updater.start("install" if body.get("action") == "install" else "check")
        elif ep == "homeassistant" and app.ha:
            err = app.ha.configure(body)
        elif ep == "name":
            err = naming.save(body.get("name"))
            if not err:
                self.wifi.rename()
                if app.ha:
                    app.ha.renamed()
        elif ep == "forget":
            await self._json(w, {"ok": True})
            await asyncio.sleep(1)
            self.wifi.forget()
            return
        else:
            await self._json(w, {"error": "unknown address"}, "404 Not Found")
            return
        if err:
            await self._json(w, {"error": err}, "400 Bad Request")
        else:
            await self._json(w, app.state_dict())
