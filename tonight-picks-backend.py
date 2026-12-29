# Eldoret Tonight's Picks: selected real linear-HD programmes, not Sky recommendations.
TONIGHT_PICKS_LOCK = threading.Lock()
TONIGHT_PICKS_CACHE = {"day": None, "expires": 0, "rows": [], "sources": 0}
TONIGHT_CHANNELS = {
    "entertainment": ("101","102","103","104","105","106","107","108","109","110"),
    "factual": ("114","123","124","125","129"),
    "film": ("301","302","303","305","307"),
    "sport": ("401","402","403","404","410","411","412","413"),
}

def _tonight_schedule(service, day):
    sid = service.get("sid")
    if not sid:
        return None
    url = f"http://atlantis.epgsky.com/as/schedule/{day}/{sid}"
    req = urllib.request.Request(url, headers={
        "x-skyott-territory": "GB", "x-skyott-provider": "SKY",
        "x-skyott-proposition": "SKYQ", "User-Agent": "Eldoret/1.0",
    })
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            result = json.loads(response.read().decode("utf-8", errors="replace"))
        if not isinstance(result, dict) or not isinstance(result.get("schedule"), list):
            return None
        return [event for block in result["schedule"] for event in block.get("events", []) if isinstance(event, dict)]
    except Exception:
        return None

def _select_tonight_picks(schedules, start, end, now):
    candidates = {key: [] for key in TONIGHT_CHANNELS}
    for category, service, events in schedules:
        for event in events:
            try:
                title = str(event.get("t") or "").strip()
                st = int(event.get("st", 0)); duration = int(event.get("d", 0)); et = st + duration
            except (ValueError, TypeError):
                continue
            if not title or duration < 20*60 or et <= max(start, now) or st >= end:
                continue
            low = " ".join(title.casefold().split())
            if any(word in low for word in ("teleshopping", "shopping channel", "programme unavailable", "this is bbc", "channel closed", "no programming", "sign off")):
                continue
            if category != "sport" and (low.startswith("bbc news") or low.startswith("itv news") or low in ("sky news", "news", "weather")):
                continue
            if et - max(st, now, start) < 15*60: 
                continue
            # Select substantial programmes, with the evening centre and current/recent starts favoured.
            central = start + 2*3600
            distance = abs(st - central) // 60
            score = 100 - min(100, distance // 3) + min(30, duration // 240)
            if st <= now < et: score += 15
            number = str(service.get("c", ""))
            row = {"channelno": number, "channel": service.get("t"), "sid": service.get("sid"),
                   "logo": sky_channel_logo_url(service), "programme": title, "synopsis": event.get("sy") or "",
                   "start": datetime.fromtimestamp(st, tz=timezone.utc).isoformat(),
                   "end": datetime.fromtimestamp(et, tz=timezone.utc).isoformat(),
                   "programmeuuid": event.get("programmeuuid"), "category": category,
                   "start_ts": st, "end_ts": et, "score": score, "_title_key": low}
            candidates[category].append(row)
    selected = []; names = set(); per_channel = {}
    targets = {"entertainment": 10, "factual": 5, "film": 5, "sport": 8}
    for category, rows in candidates.items():
        rows.sort(key=lambda row: (-row["score"], row["start_ts"], int(row["channelno"])))
        count = 0
        for row in rows:
            if count >= targets[category]: break
            key = row["_title_key"]; channel = row["channelno"]
            if key in names or per_channel.get(channel, 0) >= 2: continue
            selected.append(row); names.add(key); per_channel[channel] = per_channel.get(channel, 0) + 1; count += 1
    selected.sort(key=lambda row: (row["start_ts"], int(row["channelno"])))
    return [{k:v for k,v in row.items() if k not in ("score", "_title_key")} for row in selected]

def sky_top_picks(page=0, size=14):
    from zoneinfo import ZoneInfo
    from datetime import timedelta
    now = datetime.now(ZoneInfo("Europe/London"))
    evening = now.replace(hour=18, minute=0, second=0, microsecond=0)
    midnight = (evening + timedelta(days=1)).replace(hour=0)
    now_ts = int(now.timestamp()); start = int(evening.timestamp()); end = int(midnight.timestamp())
    day = evening.strftime("%Y%m%d")
    with TONIGHT_PICKS_LOCK:
        cache = TONIGHT_PICKS_CACHE
        if cache["day"] != day or time.monotonic() >= cache["expires"]:
            services = sky_channel_list()
            by_number = {str(s.get("c")): s for s in services
                         if str(s.get("sf", "")).lower() == "hd" and len(str(s.get("c", ""))) == 3}
            jobs = [(group, by_number[number]) for group, numbers in TONIGHT_CHANNELS.items()
                    for number in numbers if number in by_number]
            schedules = []
            # Bounded parallelism, and cache the results across all pages for ten minutes.
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {pool.submit(_tonight_schedule, service, day): (group, service)
                           for group, service in jobs}
                for future in as_completed(futures):
                    group, service = futures[future]
                    try: events = future.result()
                    except Exception: events = None
                    if events is not None: schedules.append((group, service, events))
            if schedules:
                rows = _select_tonight_picks(schedules, start, end, now_ts)
                cache.update(day=day, expires=time.monotonic()+600, rows=rows, sources=len(schedules))
            elif cache["day"] != day or not cache["rows"]:
                cache.update(day=day, expires=time.monotonic()+60, rows=[], sources=0)
            else:
                # Avoid repeated failed fetches; retain only still-relevant cached programmes.
                cache["expires"] = time.monotonic()+60
        rows = [row for row in cache["rows"] if row["end_ts"] > now_ts and row["end_ts"] > start]
        size = max(1, min(30, int(size))); total = len(rows); pages = max(1, (total+size-1)//size)
        page = min(max(0, int(page)), pages-1)
        return {"channels": rows[page*size:(page+1)*size], "page": page, "pages": pages, "total": total,
                "source": "Eldoret selections from Sky EPG", "sources": cache["sources"], "day": day,
                "error": None if cache["sources"] else "Tonight’s programme listings are temporarily unavailable."}
