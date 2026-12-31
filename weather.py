"""Daily forecast from MET Norway (api.met.no, CC BY 4.0). Follows its rules: identify the app, cache until Expires."""
import math
from collections import defaultdict
from datetime import datetime, timedelta

URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"


def heat_index(t, rh):
    """US National Weather Service formula, in Celsius. Returned only where it applies (warm and humid)."""
    if t < 27 or rh < 40:
        return round(t)
    f = t * 9 / 5 + 32
    h = (-42.379 + 2.04901523 * f + 10.14333127 * rh - .22475541 * f * rh - .00683783 * f * f - .05481717 * rh * rh
         + .00122874 * f * f * rh + .00085282 * f * rh * rh - .00000199 * f * f * rh * rh)
    return round(max(t, (h - 32) * 5 / 9))


def summarise(doc, now, tz):
    """Seven local days, starting today. Later days have only a reading every 6 hours, so highs are approximate."""
    rows = []
    for e in doc["properties"]["timeseries"]:
        t = datetime.fromisoformat(e["time"].replace("Z", "+00:00")).astimezone(tz)
        rows.append((t, e["data"]))
    rows.sort(key=lambda r: r[0])
    days, covered = defaultdict(lambda: dict(t=[], rh=[], hi=[], rain=0.0, sym=[])), None
    for t, d in rows:
        if t < now - timedelta(hours=1):
            continue
        day, now_ = days[t.date()], d["instant"]["details"]
        temp, rh = now_.get("air_temperature"), now_.get("relative_humidity")
        if temp is not None and rh is not None:
            day["t"].append(temp)
            day["rh"].append(rh)
            day["hi"].append(heat_index(temp, rh))
        block, hours = (d["next_1_hours"], 1) if "next_1_hours" in d else (d.get("next_6_hours"), 6)
        if not block:
            continue
        if covered is None or t >= covered:  # never count the same rain twice
            day["rain"] += block.get("details", {}).get("precipitation_amount") or 0
            covered = t + timedelta(hours=hours)
        day["sym"].append((abs(t.hour - 13), block.get("summary", {}).get("symbol_code", "")))
    out = []
    for i in range(7):
        date = now.date() + timedelta(days=i)
        d = days.get(date)
        if d and d["t"]:
            out.append(dict(date=date.isoformat(), day=date.strftime("%A"), rest_of_today=i == 0,
                            high=round(max(d["t"])), low=round(min(d["t"])), feels_like=max(d["hi"]),
                            humidity=round(sum(d["rh"]) / len(d["rh"])), rain_mm=round(d["rain"], 1),
                            sky=(min(d["sym"])[1].split("_")[0] if d["sym"] else "")))
    return out


def demo(now):
    skies = ["fair", "clearsky", "partlycloudy", "rain", "cloudy", "clearsky", "lightrainshowers"]
    out = []
    for i, sky in enumerate(skies):
        d, hi = now.date() + timedelta(days=i), round(31 + 2 * math.sin(i * 1.3))
        out.append(dict(date=d.isoformat(), day=d.strftime("%A"), rest_of_today=i == 0, high=hi, low=hi - 7,
                        feels_like=heat_index(hi, 65), humidity=65 + 5 * (i % 3), rain_mm=12.5 if "rain" in sky else 0,
                        sky=sky))
    return out
