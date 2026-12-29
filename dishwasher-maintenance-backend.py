# Main kitchen dishwasher maintenance capture; no control calls, no new polling.
_HC_DISH_EVENTS = frozenset((
    "SaltNearlyEmpty","RinseAidNearlyEmpty","SaltLack","RinseAidLack",
    "ProgramBlockedSaltLack","MachineCareReminder",
    "MachineCareAndFilterCleaningReminder","MachineCareAndLowMaintenanceFilterCleaningReminder",
    "SmartFilterCleaningReminder",
))
_HC_DISH_STATES = frozenset(("BSH.Common.EnumType.EventPresentState.Present",
    "BSH.Common.EnumType.EventPresentState.Off","BSH.Common.EnumType.EventPresentState.Confirmed"))
_HC_DISH_MAINT_FILE = os.path.expanduser("~/.config/eldoret/home-connect-kitchen-maintenance.json")

def _hc_dish_restored():
    data=_hc_private_snapshot_read(_HC_DISH_MAINT_FILE) or {}
    return {key:{"value":entry["value"],"at":entry.get("at")}
            for key,entry in data.items()
            if key in _HC_DISH_EVENTS and isinstance(entry,dict)
            and isinstance(entry.get("value"),str) and entry.get("value") in _HC_DISH_STATES}

def _hc_dish_restore_devices(devices):
    for device in devices:
        if isinstance(device,dict) and device.get("name")=="Main Kitchen Dishwasher":
            device["maintenance"]=_hc_dish_restored()

def _hc_dish_observe(device, kind, rawkey, value, now):
    if device.get("name") != "Main Kitchen Dishwasher":
        return None
    if kind=="NOTIFY" and rawkey=="BSH.Common.Root.ActiveProgram":
        if value is None or value=="":
            if device.get("active_program"):
                device["active_program"]=None
                device["program_options"]=[]
                device.pop("remaining_updated_at",None)
                return ("Active programme","None")
        elif isinstance(value,str) and value.startswith("Dishcare.Dishwasher.Program.") and len(value)<180:
            if device.get("active_program")!=value:
                old=device.get("active_program")
                if old:
                    device["program_options"]=[]
                    device.pop("remaining_updated_at",None)
                device["active_program"]=value
                return ("Active programme",value.split(".")[-1])
        return None
    if kind not in ("EVENT","STATUS","NOTIFY") or not rawkey.startswith("Dishcare.Dishwasher.Event."):
        return None
    key=rawkey.split(".")[-1]
    if key not in _HC_DISH_EVENTS or not isinstance(value,str) or value not in _HC_DISH_STATES:
        return None
    maintenance=device.setdefault("maintenance",_hc_dish_restored())
    previous=maintenance.get(key,{})
    if previous.get("value")==value:
        return None
    maintenance[key]={"value":value,"at":now}
    _hc_private_snapshot_write(_HC_DISH_MAINT_FILE,maintenance)
    return (key,value.split(".")[-1])
