"""Local-only announcement service. Dry-run by default, no cloud reads.
Run under Bulldog's ordinary account; never expose port 8766 externally.
"""
import copy, json, os, pathlib, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from announcement_rules import DEFAULT, EVENTS, Detector, quiet, validate
ROOT=pathlib.Path.home()/".config"/"eldoret"/"announcements"
os.umask(0o077)
ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
if ROOT.is_symlink() or ROOT.stat().st_uid!=os.getuid() or ROOT.stat().st_mode & 0o077:
    raise SystemExit("Unsafe announcement state directory")
LOCK=threading.RLock()
DETECTOR=Detector()
CFG=copy.deepcopy(DEFAULT)
LOG=[]
HEALTH={"state":"waiting","last_poll":None}
# No live sender in this pilot: delivery is always explicitly simulated.
def save(name,value):
    tmp=ROOT/(name+".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        json.dump(value,f); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,ROOT/name)
def read(name,default):
    try:
        p=ROOT/name
        if p.is_symlink() or p.stat().st_mode & 0o077: return default
        return json.loads(p.read_text())
    except (OSError,ValueError): return default
try: CFG=validate(read("settings.json",copy.deepcopy(DEFAULT)))
except (ValueError,TypeError): CFG=copy.deepcopy(DEFAULT)
LOG=read("activity.json",[])
if not isinstance(LOG,list): LOG=[]
# Always re-arm manually after restart, even if prior config was enabled.
CFG["enabled"]=False
def audit(event,result):
    LOG.append({"at":time.time(),"event":event,"result":result})
    del LOG[:-100]
    save("activity.json",LOG)
def loop():
    while True:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8765/api/announcements/cache",timeout=5) as r:
                raw=r.read(500001)
            if len(raw)>500000: raise ValueError("Oversize snapshot")
            data=json.loads(raw)
            with LOCK:
                now=time.time()
                for e in DETECTOR.observe(data,now,CFG):
                    outcome=("muted" if not CFG["enabled"] else
                             "event disabled" if not CFG["events"][e] else
                             "room disabled" if not CFG["kitchen"] else
                             "quiet hours" if quiet(CFG,now) else "dry run: would announce")
                    if e.endswith("_dishwasher") and any(x.get("event")==e and x.get("result")!="duplicate suppressed" and 0<=now-x.get("at",0)<1800 for x in LOG if isinstance(x,dict)):
                        outcome="duplicate suppressed"
                    audit(e,outcome)
                HEALTH.update(state="observing cached data",last_poll=now,
                              sources={k:bool(data.get(k)) for k in ("home_connect","ariya","zappi","fridge")})
        except Exception:
            with LOCK:
                DETECTOR.reset()
                HEALTH.update(state="cache unavailable",last_poll=time.time())
        time.sleep(15)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,obj):
        body=json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path!="/status": self.send_error(404); return
        with LOCK:
            self.reply({"config":CFG,"health":HEALTH,"activity":LOG[-30:],"mode":"dry-run"})
    def do_POST(self):
        if self.path not in ("/settings","/test","/mute"): self.send_error(404); return
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=4096 or self.headers.get("Content-Type")!="application/json":
                raise ValueError()
            p=json.loads(self.rfile.read(n))
            with LOCK:
                if self.path=="/settings":
                    cfg=validate(p)
                    save("settings.json",cfg)
                    CFG.update(cfg)
                    DETECTOR.reset()
                    audit("settings","saved; baseline reset")
                elif self.path=="/mute":
                    if p!={"confirm":True}: raise ValueError()
                    CFG["enabled"]=False
                    DETECTOR.reset()
                    save("settings.json",CFG)
                    audit("settings","master muted")
                else:
                    if p!={"confirm":True}: raise ValueError()
                    if quiet(CFG,time.time()):
                        audit("kitchen_test","quiet hours")
                    else:
                        audit("kitchen_test","dry run: would speak to Kitchen Echo Show")
                self.reply({"ok":True,"mode":"dry-run"})
        except (ValueError,TypeError,KeyError):
            self.send_error(400)
if __name__=="__main__":
    threading.Thread(target=loop,daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1",8766),Handler).serve_forever()
