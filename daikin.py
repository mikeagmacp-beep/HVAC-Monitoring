"""GO DAIKIN (Philippines) cloud client, plus simulated units for demo mode.

UNOFFICIAL: endpoints and field names come from the open-source godaikin_ph
project (Apache-2.0), not from Daikin documentation. They can change any time.
"""
import math
import random
import time

import httpx

LOGIN_URL = "https://qr5sjbuvhd.execute-api.ap-southeast-1.amazonaws.com/prod/"
DEVICE_URL = "https://jm41kogy2b.execute-api.ap-southeast-1.amazonaws.com/prod/"
MODES = {"cool": 1, "fan": 2, "dry": 4}
FANS = {"auto": 128, "low": 2, "medium": 4, "high": 8}
MODE_NAMES = {v: k for k, v in MODES.items()}
FAN_NAMES = {v: k for k, v in FANS.items()}


class DaikinError(Exception):
    pass


class LoginError(DaikinError):
    pass


def _num(value, low, high):
    """Drop missing and out-of-range readings (255 is used for 'no reading')."""
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    return value if ok and low <= value <= high else None


def to_unit(info, s):
    return {
        "id": info.get("ThingName") or s.get("thingName"),
        "name": info.get("ACName") or "Unnamed unit",
        "group": info.get("ACGroup") or "",
        "online": s.get("eventType") == "connected",
        "on": s.get("Set_OnOff") == 1,
        "mode": MODE_NAMES.get(s.get("Set_Mode"), "other"),
        "fan": FAN_NAMES.get(s.get("Set_Fan"), "other"),
        "set_temp": _num(s.get("Set_Temp"), 10, 35),
        "room_temp": _num(s.get("Sta_IDRoomTemp"), -10, 60),
        "outdoor_temp": _num(s.get("Sta_ODAirTemp"), -20, 70),
        "humidity": _num(s.get("Sta_IDRh"), 1, 100),
        "power_w": _num(s.get("Sta_ODPwrCon"), 0, 20000),
        "comp_hz": _num(s.get("Sta_ODCpFreq"), 0, 200),
        "coil_temp": _num(s.get("Sta_IDCoilTemp"), -30, 90),
        "discharge_temp": _num(s.get("Sta_ODDiscTemp"), -30, 160),
        "error": s.get("Sta_ErrCode") or 0,
        "plan_expires": info.get("planExpiredDate") or "",
        "updated": s.get("updatedOn") or "",
    }


def desired_state(cmd):
    out = {}
    if cmd.get("on") is not None:
        out["Set_OnOff"] = 1 if cmd["on"] else 0
    if cmd.get("mode") is not None:
        out["Set_Mode"] = MODES[cmd["mode"]]
    if cmd.get("fan") is not None:
        out["Set_Fan"] = FANS[cmd["fan"]]
    if cmd.get("set_temp") is not None:
        out["Set_Temp"] = cmd["set_temp"]
    return out


class DaikinClient:
    def __init__(self, username, password):
        self.username, self.password = username, password
        self.http = httpx.AsyncClient(timeout=20)
        self.token = self.user_id = None
        self.expires = 0
        self.blocked_until = 0
        self.info, self.keys = {}, {}

    async def _login(self):
        if time.time() < self.blocked_until:
            raise LoginError("Daikin login failed. Waiting 15 minutes before trying again.")
        try:
            r = await self.http.post(LOGIN_URL + "universallogin", json={
                "requestData": {"username": self.username, "password": self.password}})
            data = r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            raise DaikinError("Could not reach the Daikin login server.") from None
        if r.status_code != 200:
            raise DaikinError(f"Daikin login server returned HTTP {r.status_code}.")
        if not isinstance(data, dict) or not data.get("AccessToken") or not data.get("userID"):
            self.blocked_until = time.time() + 900
            raise LoginError("Daikin login failed. Check the username and password.")
        self.token, self.user_id = data["AccessToken"], data["userID"]
        self.expires = time.time() + int(data.get("ExpiresIn") or 3600) - 300

    async def _call(self, endpoint, payload, retry_auth=True):
        if not self.token or time.time() >= self.expires:
            await self._login()
        body = {k: (self.user_id if v == "$user" else v) for k, v in payload.items()}
        try:
            r = await self.http.post(DEVICE_URL + endpoint, json={"requestData": body},
                                     headers={"authorization": self.token})
        except httpx.HTTPError:
            raise DaikinError("Could not reach the Daikin server.") from None
        if r.status_code in (401, 403) and retry_auth:
            self.token = None
            return await self._call(endpoint, payload, False)
        if r.status_code != 200:
            raise DaikinError(f"Daikin server returned HTTP {r.status_code}.")
        try:
            return r.json()
        except ValueError:
            raise DaikinError("Daikin server sent an unexpected reply.") from None

    async def units(self):
        states = await self._call("gethomepageshadowstate", {"userID": "$user"})
        if not isinstance(states, list):
            raise DaikinError("Daikin server sent an unexpected unit list.")
        states = {i["ThingName"]: i.get("shadowState") or {} for i in states if "ThingName" in i}
        if any(t not in self.info for t in states):
            data = await self._call("gethomepage", {"type": 1, "userID": "$user"})
            rows = data.get("data") if isinstance(data, dict) else None
            self.info = {i["ThingName"]: i for i in rows or [] if "ThingName" in i}
        self.keys = {t: s.get("key", "") for t, s in states.items()}
        return [to_unit({"ThingName": t, **self.info.get(t, {})}, s) for t, s in states.items()]

    async def command(self, unit_id, cmd):
        if unit_id not in self.keys:
            raise DaikinError("Unknown unit.")
        await self._call("publishdevicestate", {
            "type": 3, "username": self.username, "thingName": unit_id,
            "key": self.keys[unit_id],
            "payload": {"state": {"desired": desired_state(cmd)}}})


class DemoClient:
    """Three invented units. Nothing here talks to real equipment."""

    def __init__(self):
        base = dict(group="Demo", online=True, mode="cool", fan="auto", humidity=58,
                    outdoor_temp=31, error=0, plan_expires="", updated="")
        self.state = {
            "demo-1": dict(base, id="demo-1", name="Demo Meeting Room", on=False, set_temp=24, room_temp=26.0),
            "demo-2": dict(base, id="demo-2", name="Demo Open Office", on=True, set_temp=22, room_temp=23.0),
            "demo-3": dict(base, id="demo-3", name="Demo Small Office", on=True, set_temp=23, room_temp=27.0),
        }

    async def units(self):
        out = []
        for u in self.state.values():
            goal = u["set_temp"] if u["on"] and u["mode"] == "cool" else 29
            if u["id"] == "demo-3" and u["on"]:
                goal = max(goal, 27)
            u["room_temp"] += (goal - u["room_temp"]) * 0.15
            cooling = u["on"] and u["mode"] != "fan"
            power = 0 if not u["on"] else 40 if not cooling else \
                round(330 + 75 * (31 - u["set_temp"]) * .6 + random.uniform(-30, 30))
            out.append(dict(u, room_temp=round(u["room_temp"]), power_w=power,
                            comp_hz=round(power / 16) if cooling else 0,
                            coil_temp=12 if cooling else 27, discharge_temp=68 if cooling else 33))
        return out

    async def command(self, unit_id, cmd):
        if unit_id not in self.state:
            raise DaikinError("Unknown unit.")
        self.state[unit_id].update({k: v for k, v in cmd.items() if v is not None})


def demo_history(now, days=14):
    """Simulated 5-minute samples so the energy page has something to show."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    rng, tz, rows = random.Random(7), ZoneInfo("Asia/Manila"), []
    for t in range(int(now - days * 86400), int(now), 300):
        d = datetime.fromtimestamp(t, tz)
        h, work = d.hour + d.minute / 60, d.weekday() < 5
        hot = 28 + 4 * math.sin((h - 8) / 24 * 2 * math.pi)
        for uid, on, st, room in (
            ("demo-1", work and (9 <= h < 11 or 14 <= h < 16), 24, 24),
            ("demo-2", work and 7.5 <= h < 21, 22, 23),
            ("demo-3", work and 8 <= h < 18, 23, 27),
        ):
            p = max(0, 330 + 45 * (31 - st) + 12 * (hot - 28) + rng.uniform(-60, 60)) if on else 0
            rows.append((uid, t, int(on), "cool", st, room if on else 29, round(p), 300, p * 300 / 3.6e6))
    return rows
