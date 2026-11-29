"""Stage 1 live kitchen-only service. No appliance commands or routine changes.
Uses the physically verified local speak-test.py, never exports its credentials.
"""
import ast, json, os, pathlib, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BASE=pathlib.Path.home()/"eldoret-alexa"
ROOT=pathlib.Path.home()/".config/eldoret/kitchen-announcements"
NAME="Main Kitchen Dishwasher"
MESSAGES={"start":"The kitchen dishwasher has started its programme.",
          "finish":"The kitchen dishwasher has finished."}
os.umask(0o077)
ROOT.mkdir(parents=True,mode=0o700,exist_ok=True)
if ROOT.is_symlink() or ROOT.stat().st_uid!=os.getuid() or ROOT.stat().st_mode&0o077:
    raise SystemExit("Unsafe local announcement directory")
STATE=ROOT/"delivery.json"
def log(*args): print(*args,flush=True)
def read():
    if not STATE.exists(): return {}
    if STATE.is_symlink() or STATE.stat().st_uid!=os.getuid() or STATE.stat().st_mode&0o077:
        raise RuntimeError("Unsafe delivery log")
    data=json.loads(STATE.read_text())
    if not isinstance(data,dict): raise RuntimeError("Invalid delivery log")
    return data
def record(kind,stamp):
    history=read()
    history[kind]=stamp
    tmp=ROOT/"delivery.tmp"
    with tmp.open("w") as f:
        json.dump(history,f); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,STATE)
def speak(kind):
    # Same proven script, fixed message only. No retry on uncertain outcome.
    runner="""import ast,sys
from pathlib import Path
p=Path('speak-test.py')
t=ast.parse(p.read_text())
c=[n for n in ast.walk(t) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='call_alexa_speak']
if len(c)!=1 or len(c[0].args)<2: raise SystemExit('Speech script changed; inspect locally')
c[0].args[1]=ast.Constant(value=sys.argv[1])
exec(compile(ast.fix_missing_locations(t),str(p.resolve()),'exec'),{'__name__':'__main__','__file__':str(p.resolve())})
"""
    try:
        p=subprocess.run([sys.executable,"-c",runner,MESSAGES[kind]],cwd=BASE,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45)
        log("Speech attempt returned",p.returncode,"for",kind)
    except subprocess.TimeoutExpired:
        log("Speech timeout; no retry",kind)
def snapshot():
    with urllib.request.urlopen("http://127.0.0.1:8765/api/home-connect/status",timeout=30) as r:
        raw=r.read(500001)
    if len(raw)>500000: raise ValueError("Oversize status")
    p=json.loads(raw)
    d=[d for d in p.get("devices",[]) if d.get("name")==NAME and d.get("type")=="Dishwasher" and d.get("model")=="SN878D26PE"]
    if p.get("stale") or p.get("sse_connected") is not True or len(d)!=1 or d[0].get("connected") is not True:
        raise RuntimeError("Live feed unavailable")
    state=str(d[0].get("status",{}).get("OperationState","")).split(".")[-1]
    if not state: raise RuntimeError("No operation state")
    return p,state
def ts(s): return datetime.fromisoformat(s.replace("Z","+00:00")).timestamp()
def deliver(kind,stamp):
    history=read()
    if stamp<=history.get(kind,0) or stamp-history.get(kind,0)<(1800 if kind=="finish" else 120):
        log("Duplicate suppressed",kind); return
    # Persist before speaking: restart or uncertain response cannot repeat it.
    record(kind,stamp)
    hour=datetime.now(ZoneInfo("Europe/London")).hour
    if hour>=22 or hour<7:
        log("Quiet hours suppressed",kind); return
    if (ROOT/"mute").exists():
        log("Master mute suppressed",kind); return
    log("Event detected",kind)
    speak(kind)
def main():
    # Never announce from historical events. Adopt an already-running cycle silently.
    baseline=None; active=False; last=None; seen=set()
    log("Kitchen announcements service starting; 22:00–07:00 quiet hours")
    while True:
        try:
            p,state=snapshot()
            now=time.time()
            if baseline is None or last is None or now-last>90 or now<last:
                baseline=now; seen.clear()
                active=state in ("Run","Pause","Paused")
                log("Armed:",state,"existing cycle adopted" if active else "waiting for start")
            else:
                events=[]
                for e in p.get("events",[]):
                    if e.get("name")!=NAME: continue
                    try: stamp=ts(e["at"])
                    except (KeyError,ValueError,TypeError,AttributeError): continue
                    identity=(e.get('at'),e.get('event'),e.get('value'))
                    if baseline<stamp<=now and now-stamp<=90 and identity not in seen:
                        seen.add(identity); events.append((stamp,e))
                for stamp,e in sorted(events,key=lambda item:item[0]):
                    k,v=e.get("event"),e.get("value")
                    if k=="Event" and v=="ProgramAborted": active=False
                    elif k=="OperationState" and v=="Run" and not active and state=="Run":
                        active=True; deliver("start",stamp)
                    elif k=="Event" and v=="ProgramFinished" and active:
                        active=False; deliver("finish",stamp)
                seen={x for x in seen if now-ts(x[0])<=90}
            last=now
        except Exception as e:
            log("Feed/delivery unavailable:",type(e).__name__)
            baseline=None; active=False; last=None
        time.sleep(10)
if __name__=="__main__": main()
