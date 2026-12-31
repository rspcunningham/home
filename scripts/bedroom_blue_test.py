"""Turn the three Bedroom lights blue for five seconds, then attempt restoration."""

import hashlib
import http.client
import json
import ssl
import time
from pathlib import Path

from hue_pair import load_credentials

ROOT = Path(__file__).resolve().parents[1]


def bridge_request(creds, method, path, body=None):
    c = http.client.HTTPSConnection(
        creds["hostname"], timeout=4, context=ssl._create_unverified_context()
    )
    try:
        c.connect()
        if (
            hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest()
            != creds["certificate_sha256"]
        ):
            raise RuntimeError("Bridge certificate mismatch")
        headers = {"hue-application-key": creds["application_key"]}
        if body is not None:
            headers["Content-Type"] = "application/json"
        c.request(
            method,
            path,
            body=json.dumps(body) if body is not None else None,
            headers=headers,
        )
        r = c.getresponse()
        data = json.loads(r.read())
        if not 200 <= r.status < 300 or data.get("errors"):
            raise RuntimeError(
                "Bridge rejected request: HTTP {}, errors {}".format(
                    r.status, data.get("errors")
                )
            )
        return data["data"]
    finally:
        c.close()


def main():
    creds = load_credentials()
    (ROOT / "outputs").mkdir(mode=0o700, exist_ok=True)

    def request(method, path, body=None):
        return bridge_request(creds, method, path, body)

    resources = request("GET", "/clip/v2/resource")
    room = next(
        x
        for x in resources
        if x["type"] == "room" and x.get("metadata", {}).get("name") == "Bedroom"
    )
    owners = {x["rid"] for x in room["children"]}
    lights = [
        x for x in resources if x["type"] == "light" and x["owner"]["rid"] in owners
    ]
    if len(lights) != 3:
        raise RuntimeError("Expected the three Bedroom lights; no changes sent")
    for light in lights:
        if (
            light["mode"] != "normal"
            or light["dynamics"]["status"] != "none"
            or light["effects"]["status"] != "no_effect"
        ):
            raise RuntimeError("Active animation detected; no changes sent")
    (ROOT / "outputs/bedroom-before-blue.json").write_text(
        json.dumps({"room": room, "lights": lights}, indent=2) + "\n"
    )
    group = next(s["rid"] for s in room["services"] if s["rtype"] == "grouped_light")
    blue = {"x": 0.1532, "y": 0.0475}
    report = {
        "requested_seconds": 5,
        "blue_xy": blue,
        "lights": [x["metadata"]["name"].strip() for x in lights],
        "restoration_errors": [],
    }
    try:
        request(
            "PUT",
            "/clip/v2/resource/grouped_light/" + group,
            {"on": {"on": True}, "color": {"xy": blue}, "dynamics": {"duration": 0}},
        )
        began = time.monotonic()
        time.sleep(0.2)
        during = {x["id"]: x for x in request("GET", "/clip/v2/resource/light")}
        report["blue_verified"] = all(
            during[x["id"]]["on"]["on"]
            and all(
                abs(during[x["id"]]["color"]["xy"][k] - blue[k]) < 0.002
                for k in ["x", "y"]
            )
            for x in lights
        )
        time.sleep(max(0, began + 5 - time.monotonic()))
        report["seconds_before_restore_commands"] = round(time.monotonic() - began, 3)
    finally:
        for light in lights:
            restore = {
                "on": light["on"],
                "dimming": {"brightness": light["dimming"]["brightness"]},
                "dynamics": {"duration": 0},
            }
            temp = light.get("color_temperature", {})
            if temp.get("mirek_valid") and temp.get("mirek") is not None:
                restore["color_temperature"] = {"mirek": temp["mirek"]}
            else:
                restore["color"] = {"xy": light["color"]["xy"]}
            for attempt in range(3):
                try:
                    request("PUT", "/clip/v2/resource/light/" + light["id"], restore)
                    break
                except Exception:  # noqa: BLE001 - keep restoring other lights after any failure
                    if attempt == 2:
                        report["restoration_errors"].append(
                            light["metadata"]["name"].strip()
                        )
                    else:
                        time.sleep(0.2)
        (ROOT / "outputs/bedroom-blue-test-result.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )
    time.sleep(0.4)
    after = {x["id"]: x for x in request("GET", "/clip/v2/resource/light")}
    report["restored_states"] = []
    for before in lights:
        current = after[before["id"]]
        temp = before.get("color_temperature", {})
        color_ok = (
            current.get("color_temperature", {}).get("mirek") == temp["mirek"]
            if temp.get("mirek_valid")
            else all(
                abs(current["color"]["xy"][k] - before["color"]["xy"][k]) < 0.002
                for k in ["x", "y"]
            )
        )
        report["restored_states"].append(
            {
                "name": before["metadata"]["name"].strip(),
                "verified": color_ok
                and current["on"] == before["on"]
                and abs(
                    current["dimming"]["brightness"] - before["dimming"]["brightness"]
                )
                < 0.5,
                "original_xy": before["color"]["xy"],
                "restored_xy": current["color"]["xy"],
                "original_brightness": before["dimming"]["brightness"],
                "restored_brightness": current["dimming"]["brightness"],
            }
        )
    (ROOT / "outputs/bedroom-blue-test-result.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
