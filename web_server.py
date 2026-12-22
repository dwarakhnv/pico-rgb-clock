# web_server.py - minimal asyncio HTTP server with two personalities:
#   phones on the setup network (192.168.4.x) -> WiFi page (captive portal)
#   everyone on your home WiFi                -> clock control panel

import asyncio
import json
import settings as settings_mod
import config
import timekeeping
import wifi_manager
from display import PATTERNS, PATTERN_KEYS

PORTAL_PREFIX = wifi_manager.AP_IP.rsplit(".", 1)[0] + "."

MODE_LABELS = {"clock": "Clock", "timer": "Timer", "stopwatch": "Stopwatch",
               "playground": "Playground"}

CSS = """<style>
body{font-family:system-ui,sans-serif;background:#111;color:#eee;margin:0;padding:16px;max-width:520px;margin:auto}
h1{font-size:1.4em}h2{font-size:1.05em;margin:0 0 10px;color:#aaa}
section{background:#1e1e1e;border-radius:10px;padding:14px;margin:12px 0}
label{display:block;margin:8px 0 4px}
input,select,button{font-size:1em;padding:8px;border-radius:6px;border:1px solid #444;background:#2a2a2a;color:#eee;box-sizing:border-box}
input[type=text],input[type=password],select{width:100%}
input[type=number]{width:5em}
button{background:#2563eb;border:0;cursor:pointer;margin:4px 4px 0 0}
button.sec{background:#444}button.warn{background:#b91c1c}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#disp{font-family:monospace;font-size:2.6em;text-align:center;letter-spacing:.15em}
.on{background:#16a34a}
#pg svg{width:100%;height:auto;background:#000;border-radius:8px;margin-top:10px}
#pg rect{stroke:#555;stroke-width:1;cursor:pointer}
.hint{color:#888;font-size:.85em}
</style>"""


PLAYGROUND_HTML = """<section id='pg'><h2>Playground</h2>
<p class='hint'>Pick a brush, then tap segments to light them. Tap again with the
same brush to turn a segment off. Hover (or long-press) a segment to see its LED numbers.</p>
<div class='row'><select id='brush' style='flex:1'></select>
<input type='color' id='pick' value='#ff0000'></div>
<svg id='pgsvg' viewBox='-8 -8 322 126' xmlns='http://www.w3.org/2000/svg'>
<defs>
<linearGradient id='gR'><stop offset='0' stop-color='#f00'/><stop offset='.2' stop-color='#ff0'/>
<stop offset='.4' stop-color='#0f0'/><stop offset='.6' stop-color='#0ff'/><stop offset='.8' stop-color='#00f'/>
<stop offset='1' stop-color='#f0f'/></linearGradient>
<linearGradient id='gRV' x2='0' y2='1'><stop offset='0' stop-color='#f00'/><stop offset='.33' stop-color='#0f0'/>
<stop offset='.66' stop-color='#00f'/><stop offset='1' stop-color='#f0f'/></linearGradient>
<linearGradient id='gF' x2='0' y2='1'><stop offset='0' stop-color='#ffd000'/><stop offset='1' stop-color='#c00'/></linearGradient>
<linearGradient id='g12'><stop id='g12a' offset='0' stop-color='#f00'/><stop id='g12b' offset='1' stop-color='#00f'/></linearGradient>
</defs></svg>
<div class='row'><button type='button' id='pgAll'>Paint all</button>
<button type='button' id='pgClear' class='sec'>Clear</button></div>
<div class='row'><input type='text' id='pgText' maxlength='5' placeholder='12:34' style='width:7em'>
<label style='margin:0'><input type='checkbox' id='pgColon' checked> colon</label>
<button type='button' id='pgShow'>Show text</button></div>
<p class='hint'>Animated patterns appear here as a still preview; on the clock they move.
Colour 1 / 2 come from Settings below. Use the mode buttons at the top to go back to the clock.</p>
</section>
<script>
(function(){
const PATTERNS=__PATTERNS__, NS='http://www.w3.org/2000/svg';
const GEOM=[[8,0,44,10],[50,8,10,44],[50,58,10,44],[8,100,44,10],[0,58,10,44],[0,8,10,44],[8,50,44,10]];
const XOFF=[0,72,174,246], CX=148;
const PFILL={rainbow:'url(#gR)',rainbow_vertical:'url(#gRV)',rainbow_digits:'url(#gR)',color_cycle:'url(#gR)',
 fire:'url(#gF)',gradient:'url(#g12)',wave:'url(#g12)',twinkle:'url(#g12)',marquee:'url(#g12)'};
const $=function(id){return document.getElementById(id)};
const svg=$('pgsvg'), brush=$('brush'), pick=$('pick');
let paint={}, ids=[], lay=null, timer=null;
brush.innerHTML="<option value='color'>Solid colour (use picker)</option>"+
 PATTERNS.map(function(p){return "<option value='"+p[0]+"'>Pattern: "+p[1]+"</option>"}).join('');
function c1(){const e=document.querySelector('[name=color1]');return e?e.value:'#ffffff'}
function c2(){const e=document.querySelector('[name=color2]');return e?e.value:'#0000ff'}
function brushVal(){return brush.value=='color'?pick.value:brush.value}
function fillFor(v){if(!v)return '#1c1c1c';if(v[0]=='#')return v;return PFILL[v]||c1()}
function redraw(){$('g12a').setAttribute('stop-color',c1());$('g12b').setAttribute('stop-color',c2());
 svg.querySelectorAll('rect[data-id]').forEach(function(r){r.setAttribute('fill',fillFor(paint[r.dataset.id]))})}
function send(){clearTimeout(timer);timer=setTimeout(function(){fetch('/api/playground',{method:'POST',
 headers:{'Content-Type':'application/json'},body:JSON.stringify({paint:paint})})},120)}
function set(id,on){if(on)paint[id]=brushVal();else delete paint[id]}
function rect(id,x,y,w,h,title){const r=document.createElementNS(NS,'rect');
 [['x',x],['y',y],['width',w],['height',h],['rx',3]].forEach(function(a){r.setAttribute(a[0],a[1])});
 r.dataset.id=id;const t=document.createElementNS(NS,'title');t.textContent=title;r.appendChild(t);
 r.addEventListener('click',function(){set(id,paint[id]!==brushVal());redraw();send()});
 svg.appendChild(r);ids.push(id)}
function leds(a){return a[2]?' - LEDs '+a[0]+'..'+a[1]+' ('+a[2]+')':''}
function glyph(ch){const g=lay.glyphs;
 if(g[ch]!==undefined)return g[ch];if(g[ch.toUpperCase()]!==undefined)return g[ch.toUpperCase()];
 return g[ch.toLowerCase()]||0}
async function init(){
 lay=await (await fetch('/api/layout')).json();
 for(let d=0;d<4;d++)for(let s=0;s<7;s++){const g=GEOM[s];
  rect('d'+d+'s'+s,XOFF[d]+g[0],g[1],g[2],g[3],'D'+(d+1)+' '+lay.seg_names[s]+leds(lay.digits[d][s]))}
 if(lay.colon_style=='line')rect('c',CX,10,10,90,'Colon'+leds(lay.colon_upper));
 else{rect('cu',CX,29,10,22,'Colon upper'+leds(lay.colon_upper));
  rect('cl',CX,59,10,22,'Colon lower'+leds(lay.colon_lower))}
 try{const st=await (await fetch('/api/state')).json();paint=st.paint||{}}catch(e){}
 redraw()}
$('pgAll').onclick=function(){ids.forEach(function(id){set(id,true)});redraw();send()};
$('pgClear').onclick=function(){paint={};redraw();send()};
$('pgShow').onclick=function(){const t=($('pgText').value.replace(':','')+'    ').slice(0,4);paint={};
 for(let d=0;d<4;d++){const m=glyph(t[d]);for(let s=0;s<7;s++)if(m&(1<<s))set('d'+d+'s'+s,true)}
 if($('pgColon').checked)ids.filter(function(i){return i[0]=='c'}).forEach(function(i){set(i,true)});
 redraw();send()};
pick.oninput=function(){brush.value='color'};
['color1','color2'].forEach(function(n){const e=document.querySelector('[name='+n+']');if(e)e.addEventListener('input',redraw)});
init();
})();
</script>"""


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
(or try http://rgbclock.local).</p>""" % opts)


def done_page(ssid):
    return _page("Saved", "<section><p>Connecting to <b>%s</b>. Watch the clock: "
                 "it shows its address when it has joined. If it doesn't within "
                 "half a minute, <a href='/setup'>check the password and try again</a>."
                 "</p></section>" % _esc(ssid))


# ---------------------------------------------------------------- control mode
def _sel(value, current):
    return " selected" if str(value) == str(current) else ""


def _chk(flag):
    return " checked" if flag else ""


def control_page(app):
    s = app.settings
    tz_opts = "".join("<option value='%s'%s>%s</option>" % (k, _sel(k, s["tz"]), _esc(label))
                      for (k, label, _o, _r) in timekeeping.TIMEZONES)
    t = app.timer.duration_ms // 1000
    modes = "".join("<button name='mode' value='%s'%s>%s</button>"
                    % (m, " class='on'" if app.mode == m else "", MODE_LABELS[m])
                    for m in app.MODES)
    body = """
<section><div id='disp'>--:--</div>
<form method='post' action='/mode' class='row'>%(modes)s</form></section>

<section><h2>Timer (MM:SS)</h2>
<form method='post' action='/timer'>
<div class='row'><input type='number' name='min' min='0' max='99' value='%(tm)d'> :
<input type='number' name='sec' min='0' max='59' value='%(ts)d'>
<button name='act' value='set'>Set</button></div>
<div class='row'><button name='act' value='start'>Start</button>
<button name='act' value='pause' class='sec'>Pause</button>
<button name='act' value='reset' class='sec'>Reset</button></div>
</form></section>

<section><h2>Stopwatch</h2>
<form method='post' action='/stopwatch' class='row'>
<button name='act' value='start'>Start</button>
<button name='act' value='stop' class='sec'>Stop</button>
<button name='act' value='reset' class='sec'>Reset</button>
</form></section>

<section><h2>Settings</h2>
<form method='post' action='/settings'>
<label>Timezone</label><select name='tz'>%(tz)s</select>
<label>Time format</label>
<select name='hour_format'><option value='12'%(h12)s>12 hour</option>
<option value='24'%(h24)s>24 hour</option></select>
<label><input type='checkbox' name='leading_zero' value='1'%(lz)s> Leading zero in 12h (09:41)</label>
<label><input type='checkbox' name='colon_blink' value='1'%(cb)s> Blink colon</label>
<label>Colour profile</label>
<select name='color_mode'>%(pat)s</select>
<div class='row'><label>Colour 1 <input type='color' name='color1' value='%(c1)s'></label>
<label>Colour 2 <input type='color' name='color2' value='%(c2)s'></label></div>
<label>Gradient direction</label>
<select name='gradient_dir'><option value='horizontal'%(gh)s>Left to right</option>
<option value='vertical'%(gv)s>Top to bottom</option></select>
<label>Animation speed: <span id='sv'>%(sp)d</span></label>
<input type='range' name='speed' min='1' max='10' value='%(sp)d' style='width:100%%'
 oninput="document.getElementById('sv').textContent=this.value">
<label>Brightness: <span id='bv'>%(br)d</span>%%</label>
<input type='range' name='brightness' min='1' max='100' value='%(br)d' style='width:100%%'
 oninput="document.getElementById('bv').textContent=this.value">
<h3>Night dimming</h3>
<label><input type='checkbox' name='night_enabled' value='1'%(ne)s> Dim the clock at night</label>
<div class='row'><label>From <input type='time' name='night_start' value='%(ns)s'></label>
<label>to <input type='time' name='night_end' value='%(nend)s'></label></div>
<label>Night brightness: <span id='nbv'>%(nb)d</span>%%</label>
<input type='range' name='night_brightness' min='1' max='100' value='%(nb)d' style='width:100%%'
 oninput="document.getElementById('nbv').textContent=this.value">
<p id='nstat' style='opacity:.7'></p>
<p><button>Save settings</button></p>
</form></section>

%(playground)s

%(extras)s

<section><h2>WiFi</h2>
<form method='get' action='/setup'><button class='sec'>Change WiFi</button></form>
<form method='post' action='/forget' onsubmit="return confirm('Forget WiFi and open the setup network?')">
<button class='warn'>Forget WiFi</button></form></section>

<script>
async function poll(){try{const r=await fetch('/api/state');const s=await r.json();
let t=s.text.replace(/ /g,'\\u00a0');
document.getElementById('disp').textContent=t.slice(0,2)+(s.colon?':':'\\u00a0')+t.slice(2);
document.getElementById('nstat').textContent=s.night?('Night dimming is on now (showing '+s.shown_brightness+'%%)'):'';paintExtras(s);}catch(e){}}
poll();setInterval(poll,1000);
</script>""" % {
        "modes": modes, "tm": t // 60, "ts": t % 60, "tz": tz_opts,
        "h12": _sel(12, s["hour_format"]), "h24": _sel(24, s["hour_format"]),
        "lz": _chk(s["leading_zero"]), "cb": _chk(s["colon_blink"]),
        "pat": "".join("<option value='%s'%s>%s</option>" % (k, _sel(k, s["color_mode"]), _esc(lbl))
                       for (k, lbl) in PATTERNS),
        "sp": int(s.get("speed", 5)),
        "playground": PLAYGROUND_HTML.replace("__PATTERNS__", json.dumps(PATTERNS)),
        "extras": EXTRAS_HTML,
        "c1": _esc(s["color1"]), "c2": _esc(s["color2"]),
        "gh": _sel("horizontal", s["gradient_dir"]), "gv": _sel("vertical", s["gradient_dir"]),
        "br": int(s["brightness"]),
        "ne": _chk(s.get("night_enabled")),
        "ns": _esc(s.get("night_start", "22:00")),
        "nend": _esc(s.get("night_end", "07:00")),
        "nb": int(s.get("night_brightness", 20)),
    }
    return _page("RGB Clock", body)


# Home Assistant + software update: filled in from /api/state.
EXTRAS_HTML = """
<section><h2>Home Assistant</h2><p id='hast' style='opacity:.7'></p>
<label>Server IP address</label><input type='text' id='hahost' placeholder='192.168.1.20' autocapitalize='none'>
<label>Port</label><input type='number' id='haport' value='1883'>
<label>MQTT user</label><input type='text' id='hauser' placeholder='rgbclock' autocapitalize='none'>
<label>MQTT password</label><input type='password' id='hapass' autocomplete='off'>
<p><button id='hasave'>Save &amp; connect</button></p>
<p id='hamsg' style='opacity:.7'>Leave the address empty to switch this off.</p></section>

<section><h2>Software update</h2><p id='upst' style='opacity:.7'></p>
<p id='upchk' style='opacity:.7'></p>
<div class='row'><button id='upcheck' class='sec'>Check for updates</button>
<button id='upgo' style='display:none'>Update now</button></div></section>
<script>
(function(){
const $=id=>document.getElementById(id);let filled=false;
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
window.paintExtras=function(s){
 const h=s.ha,u=s.update;
 if(h){$('hast').textContent={off:'Not set up. The clock works fine without it.',waiting:'Waiting for WiFi.',connecting:'Connecting\u2026',
   connected:'Connected to '+h.host+'.',error:'Not connected: '+h.error+'. Retrying by itself.'}[h.state];
  if(!filled){filled=true;$('hahost').value=h.host;$('haport').value=h.port;$('hauser').value=h.user}
  $('hapass').placeholder=h.host?'saved (unchanged)':''}
 if(u){const n=u.changed?u.changed.length:0;let t='Installed: '+u.installed_name+(u.installed?' ('+u.installed.date+')':'')+'. ';
  if(!u.repo)t+='No GitHub repo set in config.py yet.';
  else if(u.busy==='checking')t+='Downloading from GitHub and comparing\u2026';
  else if(u.busy==='installing')t+='Installing\u2026 '+u.percent+'%';
  else if(u.busy==='restarting')t+='Restarting with the new version. This page comes back by itself.';
  else if(u.error)t+='Update check failed: '+u.error+'.';
  else if(u.trial)t+='Trying out the new version. It is kept once it has run well for half a minute.';
  else if(n)t+='Update available, '+n+(n===1?' file':' files')+', '+u.latest.date+': "'+u.latest.message.split('\\n')[0]+'"';
  else if(u.changed)t+='Up to date.';
  if(u.failed&&!u.busy)t+=' The last update ('+u.failed.slice(0,7)+') did not start properly, so the previous version was put back.';
  const k=u.last_check;$('upchk').textContent=k?'Last checked: '+k.time+'. Checks so far: '+k.count+'. The last one made '+k.requests+(k.requests===1?' request':' requests')+' to GitHub.':'Never checked.';
  $('upst').textContent=t;$('upcheck').disabled=!!u.busy||!u.repo||u.trial;$('upgo').disabled=!!u.busy;
  $('upgo').style.display=n&&!u.trial?'':'none'}};
$('hasave').onclick=async()=>{try{const r=await post('/api/homeassistant',{host:$('hahost').value,port:$('haport').value,user:$('hauser').value,password:$('hapass').value}),j=await r.json();
 $('hamsg').textContent=r.ok?'Saved.':j.error;if(r.ok)$('hapass').value=''}catch(e){$('hamsg').textContent='Could not reach the clock.'}};
$('upcheck').onclick=()=>post('/api/update',{action:'check'});
$('upgo').onclick=()=>{if(confirm('Install the update? The clock goes dark for a few seconds.'))post('/api/update',{action:'install'})};
})();
</script>"""


def _apply_settings_form(app, f):
    s = dict(app.settings)
    if f.get("tz") in [z[0] for z in timekeeping.TIMEZONES]:
        s["tz"] = f["tz"]
    if f.get("hour_format") in ("12", "24"):
        s["hour_format"] = int(f["hour_format"])
    s["leading_zero"] = f.get("leading_zero") == "1"
    s["colon_blink"] = f.get("colon_blink") == "1"
    if f.get("color_mode") in PATTERN_KEYS:
        s["color_mode"] = f["color_mode"]
    for k in ("color1", "color2"):
        v = f.get(k, "")
        if len(v) == 7 and v[0] == "#":
            s[k] = v
    if f.get("gradient_dir") in ("horizontal", "vertical"):
        s["gradient_dir"] = f["gradient_dir"]
    try:
        s["speed"] = max(1, min(10, int(f.get("speed", s.get("speed", 5)))))
    except ValueError:
        pass
    try:
        s["brightness"] = max(1, min(100, int(f.get("brightness", s["brightness"]))))
    except ValueError:
        pass
    s["night_enabled"] = f.get("night_enabled") == "1"
    for k in ("night_start", "night_end"):
        m = app._minutes(f.get(k, "")[:5], None)
        if m is not None:
            s[k] = "%02d:%02d" % (m // 60, m % 60)
    try:
        s["night_brightness"] = max(1, min(100, int(f.get("night_brightness",
                                                          s.get("night_brightness", 20)))))
    except ValueError:
        pass
    settings_mod.save(s)
    app.update_settings(s)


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
        app = self.app
        if method == "GET" and path == "/":
            await self._send(w, "200 OK", control_page(app))
        elif path == "/api/state":
            await self._send(w, "200 OK", json.dumps(app.state_dict()), "application/json")
        elif path == "/api/layout":
            await self._send(w, "200 OK", json.dumps(app.display.layout.describe_json()),
                             "application/json")
        elif method == "POST" and path in ("/api/homeassistant", "/api/update"):
            try:
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                await self._send(w, "400 Bad Request", '{"error":"bad request"}',
                                 "application/json")
                return
            err = None
            if path == "/api/update":
                if app.updater:
                    app.updater.start("install" if data.get("action") == "install" else "check")
            elif app.ha:
                err = app.ha.configure(data)
            await self._send(w, "400 Bad Request" if err else "200 OK",
                             json.dumps({"error": err} if err else {"ok": True}),
                             "application/json")
        elif method == "POST" and path == "/api/playground":
            try:
                data = json.loads(raw)
                app.set_paint(data.get("paint", {}))
                await self._send(w, "200 OK", json.dumps({"paint": app.paint}), "application/json")
            except (ValueError, AttributeError):
                await self._send(w, "400 Bad Request", "bad json", "text/plain")
        elif method == "POST" and path == "/mode":
            app.set_mode(f.get("mode", "clock"))
            await self._redirect(w)
        elif method == "POST" and path == "/timer":
            act = f.get("act")
            if act == "set":
                try:
                    app.timer.set(int(f.get("min") or 0) * 60 + int(f.get("sec") or 0))
                except ValueError:
                    pass
            elif act == "start":
                app.timer.start()
            elif act == "pause":
                app.timer.pause()
            elif act == "reset":
                app.timer.reset()
            app.set_mode("timer")
            await self._redirect(w)
        elif method == "POST" and path == "/stopwatch":
            act = f.get("act")
            if act == "start":
                app.stopwatch.start()
            elif act == "stop":
                app.stopwatch.stop()
            elif act == "reset":
                app.stopwatch.reset()
            app.set_mode("stopwatch")
            await self._redirect(w)
        elif method == "POST" and path == "/settings":
            _apply_settings_form(app, f)
            await self._redirect(w)
        elif method == "POST" and path == "/forget":
            await self._send(w, "200 OK", _page("WiFi forgotten",
                             "<p>Join the <b>%s</b> network to set it up again.</p>"
                             % _esc(config.AP_SSID)))
            await asyncio.sleep(1)
            self.wifi.forget()
        else:
            await self._send(w, "404 Not Found", "Not found", "text/plain")
