import copy
import unittest
from datetime import datetime, timezone
from announcement_rules import DEFAULT, Detector, quiet, validate

T=datetime(2026,11,29,10,tzinfo=timezone.utc).timestamp()
def iso(t): return datetime.fromtimestamp(t,timezone.utc).isoformat()
def hc(t,value="ProgramFinished"):
    return {"home_connect":{"sse_connected":True,"stale":False,
        "devices":[{"name":"Kitchen Dishwasher","type":"Dishwasher","connected":True}],
        "events":[{"at":iso(t),"name":"Kitchen Dishwasher","event":"Event","value":value}]}}
def charge(t,charging,state,code=3,plug="C2"):
    return {"ariya":{"connected":True,"checked_at":iso(t),"last_vehicle_update":iso(t),"plugged_in":True,"charging":charging},
            "zappi":{"connected":True,"checked_at":iso(t),"charging_state":state,"raw_status_code":code,"raw_plug_code":plug}}
def fridge(t,door):
    return {"fridge":{"connected":True,"checked_at":iso(t),"doors":{"cooler":door}}}
class Rules(unittest.TestCase):
    def setUp(self): self.d=Detector(); self.c=copy.deepcopy(DEFAULT)
    def obs(self,data,offset): return self.d.observe(data,T+offset,self.c)
    def test_defaults_and_quiet(self):
        self.assertFalse(self.c["enabled"])
        self.assertFalse(any(self.c["events"].values()))
        self.assertTrue(quiet(self.c,T+13*3600))
        self.assertFalse(quiet(self.c,T))
        self.assertEqual(validate(self.c),self.c)
    def test_dishwasher_old_aborted_and_duplicate(self):
        self.assertEqual(self.obs(hc(T-5),0),[])
        self.assertEqual(self.obs(hc(T+10,"ProgramAborted"),15),[])
        self.assertEqual(self.obs(hc(T+20),30),["kitchen_dishwasher"])
        self.assertEqual(self.obs(hc(T+20),45),[])
    def test_hc_recovery(self):
        self.obs(hc(T-1),0)
        self.obs({},15)
        self.assertEqual(self.obs(hc(T+12),30),[])
    def test_charge_complete(self):
        self.assertEqual(self.obs(charge(T,True,"Charging"),0),[])
        self.assertEqual(self.obs(charge(T+15,False,"Complete",5,"B1"),15),["ariya_complete"])
        self.assertEqual(self.obs(charge(T+30,False,"Complete",5,"B1"),30),[])
    def test_charge_paused(self):
        self.obs(charge(T,True,"Charging"),0)
        self.assertEqual(self.obs(charge(T+15,False,"Paused",1,"B1"),15),[])
        self.assertEqual(self.obs(charge(T+30,False,"Complete",5,"B1"),30),[])
    def test_door_once(self):
        self.obs(fridge(T,"closed"),0)
        self.obs(fridge(T+15,"open"),15)
        found=[]
        for offset in range(30,421,15):
            stamp=T+15+((offset-15)//60)*60
            found+=self.obs(fridge(stamp,"open"),offset)
        self.assertEqual(found,["fridge_door"])
    def test_open_on_start_no_alert(self):
        found=[]
        for offset in range(0,421,15): found+=self.obs(fridge(T+offset,"open"),offset)
        self.assertEqual(found,[])
    def test_gap_resets_charge(self):
        self.obs(charge(T,True,"Charging"),0)
        self.assertEqual(self.obs(charge(T+90,False,"Complete",5,"B1"),90),[])
if __name__=="__main__": unittest.main()
