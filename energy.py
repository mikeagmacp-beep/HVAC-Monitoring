"""Energy totals and savings checks. Plain arithmetic - no AI in this file."""
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Manila")
MIN_DAYS = 3  # logged time needed before projecting a month


def hours_for(cfg, uid):
    """A unit's own operating hours, or the default ones."""
    return (cfg.get("units") or {}).get(uid) or cfg


def is_open(h, d):
    """True if local time d is inside operating hours. Same start and end = 24 hours.
    If the end is earlier than the start, the shift runs past midnight and belongs to the day it began."""
    now, start, end = d.strftime("%H:%M"), h["open"], h["close"]
    today, before = d.weekday() in h["workdays"], (d - timedelta(days=1)).weekday() in h["workdays"]
    if start == end:
        return today
    if start < end:
        return today and start <= now < end
    return (today and now >= start) or (before and now < end)


def periods(h, d):
    """Operating periods (start, end) near local time d. Empty for 24-hour schedules, which have no end."""
    if h["open"] == h["close"]:
        return []
    out = []
    for back in (-2, -1, 0, 1):
        day = d + timedelta(days=back)
        if day.weekday() in h["workdays"]:
            start, end = (day.replace(hour=int(t[:2]), minute=int(t[3:]), second=0, microsecond=0)
                          for t in (h["open"], h["close"]))
            out.append((start, end + timedelta(days=1) if end < start else end))
    return out


def analyse(rows, units, cfg, days):
    """rows: (unit, ts, on, mode, set_temp, room_temp, power_w, secs, kwh)"""
    daily = defaultdict(lambda: [0.0, 0.0])
    per = defaultdict(lambda: defaultdict(float))
    for uid, ts, on, mode, st, room, power, secs, kwh in rows:
        d = datetime.fromtimestamp(ts, TZ)
        inside = is_open(hours_for(cfg, uid), d)
        p = per[uid]
        p["secs"] += secs
        p["kwh"] += kwh
        daily[d.date().isoformat()][0 if inside else 1] += kwh
        if not on:
            continue
        p["run"] += secs
        p["after_run"] += 0 if inside else secs
        p["after_kwh"] += 0 if inside else kwh
        if mode == "cool" and st is not None:
            p["cool"] += secs
            p["set_secs"] += st * secs
            if inside and st < cfg["target_temp"]:
                gap = cfg["target_temp"] - st
                p["low_secs"] += secs
                p["low_save"] += kwh * min(.5, gap * cfg["pct_per_degree"] / 100)
            if room is not None and room - st >= 3:
                p["miss"] += secs

    names = {u["id"]: u["name"] for u in units}
    rate, recs, table = cfg["tariff"], [], []
    logged = max((p["secs"] for p in per.values()), default=0) / 86400

    def add(uid, kind, title, detail, kwh=None, action=None):
        d = per[uid]["secs"] / 86400
        month = kwh / d * 30 if kwh is not None and d >= MIN_DAYS else None
        recs.append(dict(unit=uid, name=names.get(uid, uid), kind=kind, title=title, detail=detail,
                         kwh_month=month and round(month, 1), peso_month=month and round(month * rate),
                         action=action))

    for uid, p in per.items():
        if uid not in names:
            continue
        table.append(dict(id=uid, name=names[uid], kwh=round(p["kwh"], 2), cost=round(p["kwh"] * rate),
                          run_hours=round(p["run"] / 3600, 1), after_hours=round(p["after_run"] / 3600, 1),
                          after_kwh=round(p["after_kwh"], 2), days_logged=round(p["secs"] / 86400, 1),
                          avg_set=round(p["set_secs"] / p["cool"], 1) if p["cool"] else None))
        if p["cool"] > 7200 and p["kwh"] == 0:
            add(uid, "data", "No power reading from this unit",
                "It has been cooling, but reports 0 W. Its kWh and savings cannot be calculated.")
            continue
        if p["after_run"] >= 3600 and p["after_kwh"] > 0:
            h = hours_for(cfg, uid)
            add(uid, "save", "Turn off outside operating hours",
                f"Ran {p['after_run']/3600:.1f} h outside its operating hours ({h['open']}-{h['close']}) and used "
                f"{p['after_kwh']:.1f} kWh. The saving assumes none of that running was needed.", p["after_kwh"])
        if p["low_secs"] >= 3600 and p["low_save"] > 0:
            add(uid, "save", f"Try {cfg['target_temp']}°C during operating hours",
                f"Set below {cfg['target_temp']}°C for {p['low_secs']/3600:.1f} operating hours. The saving is a rough "
                f"estimate using {cfg['pct_per_degree']:g}% per degree. Check comfort and humidity first.",
                p["low_save"], {"set_temp": cfg["target_temp"]})
        if p["cool"] >= 7200 and p["miss"] / p["cool"] >= .4:
            add(uid, "check", "Room is not reaching the set temperature",
                f"Room was 3°C or more above set for {p['miss']/p['cool']*100:.0f}% of cooling time. Check filter, "
                "coil, open doors, heat load, unit sizing and refrigerant charge.")
    for u in units:
        if u["error"]:
            add(u["id"], "check", f"Error code {u['error']}", "The unit is reporting a fault. Have it checked.")
    recs.sort(key=lambda r: -(r["kwh_month"] or 0))
    total = sum(p["kwh"] for p in per.values())
    return dict(days=days, days_logged=round(logged, 1), enough=logged >= MIN_DAYS, min_days=MIN_DAYS,
                kwh=round(total, 1), cost=round(total * rate),
                month_kwh=round(total / logged * 30, 1) if logged >= MIN_DAYS else None,
                month_cost=round(total / logged * 30 * rate) if logged >= MIN_DAYS else None,
                save_kwh=round(sum(r["kwh_month"] or 0 for r in recs), 1),
                save_peso=sum(r["peso_month"] or 0 for r in recs),
                daily=[dict(date=k, work=round(v[0], 2), after=round(v[1], 2)) for k, v in sorted(daily.items())],
                units=table, recommendations=recs)
