"""
GO DAIKIN (Philippines) - READ-ONLY connection test

Lists your units and their current readings. It contains no control commands,
so it cannot switch a unit on/off or change a setting.

Run:  python daikin_read_test.py      (Python 3.8+, nothing to install)

Your password is typed at the prompt, is not shown, and is not saved.
It is sent over HTTPS to LOGIN_URL below. This is an UNOFFICIAL method:
the addresses come from the open-source godaikin_ph project (Apache-2.0),
not from Daikin documentation.
"""

import getpass
import json
import sys
import urllib.error
import urllib.request

LOGIN_URL = "https://qr5sjbuvhd.execute-api.ap-southeast-1.amazonaws.com/prod/"
DEVICE_URL = "https://jm41kogy2b.execute-api.ap-southeast-1.amazonaws.com/prod/"

MODES = {1: "Cool", 2: "Fan", 4: "Dry"}


class TestError(Exception):
    pass


def post(base, endpoint, request_data, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["authorization"] = token
    req = urllib.request.Request(
        base + endpoint,
        data=json.dumps({"requestData": request_data}).encode(),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as err:
        raise TestError(f"{endpoint}: server returned HTTP {err.code}") from None
    except (urllib.error.URLError, TimeoutError) as err:
        raise TestError(f"{endpoint}: could not connect ({err})") from None
    except ValueError:
        raise TestError(f"{endpoint}: reply was not in the expected format") from None


def login(username, password):
    data = post(LOGIN_URL, "universallogin", {"username": username, "password": password})
    token = data.get("AccessToken") if isinstance(data, dict) else None
    user_id = data.get("userID") if isinstance(data, dict) else None
    if not token or not user_id:
        message = data.get("message") if isinstance(data, dict) else None
        raise TestError(f"Login failed: {message or 'no access token returned'}")
    return token, user_id


def read_units(token, user_id):
    states = post(DEVICE_URL, "gethomepageshadowstate", {"userID": user_id}, token)
    info = post(DEVICE_URL, "gethomepage", {"type": 1, "userID": user_id}, token)
    if not isinstance(states, list) or not isinstance(info, dict):
        raise TestError("Logged in, but the unit list was not in the expected format")
    names = {i["ThingName"]: i for i in info.get("data") or [] if "ThingName" in i}
    return [
        (names.get(s["ThingName"], {}), s.get("shadowState") or {})
        for s in states
        if "ThingName" in s
    ]


def show(info, state):
    def value(key, unit=""):
        return f"{state[key]}{unit}" if state.get(key) is not None else "not reported"

    online = state.get("eventType") == "connected"
    mode = MODES.get(state.get("Set_Mode"), f"code {state.get('Set_Mode')}")
    print(f"\n{info.get('ACName') or 'Unnamed unit'}  (group: {info.get('ACGroup') or '-'})")
    print(f"  Online       : {'yes' if online else 'NO - readings below may be old'}")
    print(f"  Power        : {'ON' if state.get('Set_OnOff') == 1 else 'OFF'}")
    print(f"  Mode         : {mode}")
    print(f"  Room temp    : {value('Sta_IDRoomTemp', ' C')}")
    print(f"  Set temp     : {value('Set_Temp', ' C')}")
    print(f"  Power draw   : {value('Sta_ODPwrCon', ' W')}")
    print(f"  Error code   : {value('Sta_ErrCode')}")
    print(f"  Last update  : {value('updatedOn')}")
    print(f"  Plan expires : {info.get('planExpiredDate') or 'not reported'}")


def main():
    print("GO DAIKIN read-only test")
    username = input("GO DAIKIN email/username: ").strip()
    password = getpass.getpass("Password (hidden while typing): ")
    try:
        token, user_id = login(username, password)
        print("Login OK")
        units = read_units(token, user_id)
    except TestError as err:
        print(f"\nTEST FAILED - {err}")
        return 1
    if not units:
        print("\nLogin worked, but no units were found on this account.")
        return 1
    print(f"Units found: {len(units)}")
    for info, state in units:
        show(info, state)
    print("\nTEST PASSED")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 1
    except Exception as err:  # show the problem instead of closing the window
        where = err.__traceback__
        while where.tb_next:
            where = where.tb_next
        print(f"\nTEST FAILED - unexpected data: {type(err).__name__}: {err} (line {where.tb_lineno})")
        code = 1
    try:
        input("\nPress Enter to close this window...")
    except (EOFError, KeyboardInterrupt):
        pass
    sys.exit(code)
