"""Eldoret announcement pilot: pure event detector, no network or device commands."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

EVENTS = {
    "kitchen_dishwasher": "The kitchen dishwasher has finished.",
    "utility_dishwasher": "The utility dishwasher has finished.",
    "ariya_complete": "The Ariya has finished charging.",
    "fridge_door": "The fridge or freezer door has been left open.",
}
TARGET = "Kitchen Echo Show"
DEFAULT = {"enabled": False, "kitchen": False, "events": dict.fromkeys(EVENTS, False),
           "quiet_start": "22:00", "quiet_end": "07:00", "door_seconds": 300}
def parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
def fresh(p, now, maximum=300):
    try:
        return (p.get("connected") is True and not p.get("error")
                and not p.get("stale") and 0 <= now-parse_time(p["checked_at"]) <= maximum)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
def quiet(cfg, now):
    t = datetime.fromtimestamp(now, ZoneInfo("Europe/London")).strftime("%H:%M")
    a,b = cfg["quiet_start"],cfg["quiet_end"]
    return a == b or (a <= t < b if a < b else t >= a or t < b)
def validate(cfg):
    if not isinstance(cfg,dict) or set(cfg)!=set(DEFAULT):
        raise ValueError("Invalid settings")
    if type(cfg["enabled"]) is not bool or type(cfg["kitchen"]) is not bool:
        raise ValueError("Invalid switch")
    if not isinstance(cfg["events"],dict) or set(cfg["events"])!=set(EVENTS) or any(type(x) is not bool for x in cfg["events"].values()):
        raise ValueError("Invalid event switches")
    for k in ("quiet_start","quiet_end"):
        s=cfg[k]
        if not isinstance(s,str) or len(s)!=5 or datetime.strptime(s,"%H:%M").strftime("%H:%M")!=s:
            raise ValueError("Invalid quiet hours")
    if type(cfg["door_seconds"]) is not int or not 120<=cfg["door_seconds"]<=1800:
        raise ValueError("Invalid door delay")
    return cfg

class Detector:
    def __init__(self):
        self.reset()
    def reset(self):
        self.baseline=None
        self.hc_seen=set()
        self.charge=None
        self.doors={}
        self.last_poll=None
    def observe(self, snapshot, now, cfg):
        """Return event keys, including suppressed events for the audit log.
        A restart, config change, or polling gap always establishes a new baseline.
        """
        if self.last_poll is None or not 0<=now-self.last_poll<=45:
            self.reset()
            self.baseline=now
        self.last_poll=now
        found=[]
        hc=snapshot.get("home_connect") or {}
        # Explicit SSE completion only. No inference from idle or zero remaining.
        if not hc.get("stale") and hc.get("sse_connected") is True:
            devices=hc.get("devices") or []
            for e in hc.get("events") or []:
                try:
                    stamp=parse_time(e["at"])
                    identity=(e["at"],e["name"],e["event"],e["value"])
                    if identity in self.hc_seen or not self.baseline < stamp <= now or now-stamp>90:
                        continue
                    self.hc_seen.add(identity)
                    if e["event"]!="Event" or e["value"]!="ProgramFinished":
                        continue
                    name=e["name"]
                    d=next((d for d in devices if d.get("name")==name and d.get("connected") is True and str(d.get("type","")).lower()=="dishwasher"),None)
                    if not d: continue
                    # Ambiguous names fail closed; verify actual household names before enablement.
                    n=name.lower()
                    room="kitchen" if "kitchen" in n and "utility" not in n else "utility" if "utility" in n and "kitchen" not in n else None
                    if room and sum(1 for x in devices if room in str(x.get("name","")).lower() and str(x.get("type","")).lower()=="dishwasher")==1:
                        found.append(room+"_dishwasher")
                except (KeyError, ValueError, TypeError, AttributeError):
                    continue
        else:
            # Do not replay events after connectivity recovery.
            self.baseline=now
            self.hc_seen.clear()
        # Require explicit Zappi Complete plus fresh car confirmation, after observed charging.
        car=snapshot.get("ariya") or {}
        z=snapshot.get("zappi") or {}
        try:
            valid=fresh(car,now) and fresh(z,now) and 0<=now-parse_time(car["last_vehicle_update"])<=300
        except (KeyError,ValueError,TypeError,AttributeError):
            valid=False
        if not valid or car.get("plugged_in") is not True or z.get("raw_plug_code") not in ("B1","B2","C1","C2"):
            self.charge=None
        elif z.get("charging_state")=="Charging" and car.get("charging") is True:
            self.charge="charging"
        elif z.get("charging_state")=="Complete" and z.get("raw_status_code")==5 and car.get("charging") is False:
            if self.charge=="charging":
                found.append("ariya_complete")
            self.charge=None
        elif z.get("charging_state") in ("Fault","Vehicle unplugged","Paused") or z.get("raw_mode_code")==4:
            self.charge=None
        # Count only distinct fresh observations after a confirmed closed-to-open transition.
        fridge=snapshot.get("fridge") or {}
        if not fresh(fridge,now,150):
            self.doors={}
        else:
            stamp=parse_time(fridge["checked_at"])
            for door in ("cooler","freezer","cvroom"):
                v=(fridge.get("doors") or {}).get(door)
                prior=self.doors.get(door)
                if v not in ("open","closed"):
                    self.doors.pop(door,None)
                elif v=="closed":
                    self.doors[door]=("closed",stamp,stamp,False)
                elif not prior or stamp-prior[2]>150 or stamp<prior[2]:
                    self.doors[door]=("open",None,stamp,False)
                elif prior[0]=="closed":
                    if stamp>prior[2]: self.doors[door]=("open",stamp,stamp,False)
                elif stamp>prior[2]:
                    start=prior[1]
                    fired=prior[3]
                    if start is not None and not fired and stamp-start>=cfg["door_seconds"]:
                        found.append("fridge_door")
                        fired=True
                    self.doors[door]=("open",start,stamp,fired)
        if len(self.hc_seen)>1000:
            # Retain recent IDs only; older events cannot pass the 90-second gate.
            self.hc_seen={x for x in self.hc_seen if now-parse_time(x[0])<=90}
        return list(dict.fromkeys(found))
