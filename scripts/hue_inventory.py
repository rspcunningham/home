"""Save a bridge inventory and sample its event stream for eight seconds."""

import collections
import hashlib
import http.client
import json
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path

from hue_pair import load_credentials

root = Path(__file__).resolve().parents[1]
creds = load_credentials()
(root / "outputs").mkdir(mode=0o700, exist_ok=True)
host = creds["hostname"]


def connection():
    c = http.client.HTTPSConnection(
        host, timeout=5, context=ssl._create_unverified_context()
    )
    c.connect()
    if (
        hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest()
        != creds["certificate_sha256"]
    ):
        c.close()
        raise RuntimeError("Bridge certificate differs from saved pairing identity")
    return c


headers = {"hue-application-key": creds["application_key"]}
c = connection()
try:
    start = time.monotonic()
    c.request("GET", "/clip/v2/resource", headers=headers)
    r = c.getresponse()
    payload = json.loads(r.read())
    duration = round((time.monotonic() - start) * 1000, 1)
    if r.status != 200 or payload.get("errors"):
        raise RuntimeError("Inventory read failed; HTTP " + str(r.status))
    resources = payload["data"]
finally:
    c.close()
(root / "outputs/hue-resource-inventory.json").write_text(
    json.dumps(
        {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "bridge_id": creds["bridge_id"],
            "resources": resources,
        },
        indent=2,
    )
    + "\n"
)
counts = dict(sorted(collections.Counter(x["type"] for x in resources).items()))
by_id = {x["id"]: x for x in resources}
devices = [x for x in resources if x["type"] == "device"]
lights = [x for x in resources if x["type"] == "light"]
rooms = [x for x in resources if x["type"] == "room"]
summary = {
    "inventory_http_status": 200,
    "inventory_duration_ms": duration,
    "resource_counts": counts,
    "rooms": [],
    "lights": [],
    "accessories": [],
}
for room in rooms:
    children = {x["rid"] for x in room.get("children", [])}
    names = [
        l.get("metadata", {}).get("name")
        for l in lights
        if l.get("owner", {}).get("rid") in children
    ]
    summary["rooms"].append(
        {"name": room.get("metadata", {}).get("name"), "lights": names}
    )
for light in lights:
    owner = by_id.get(light.get("owner", {}).get("rid"), {})
    services = [by_id.get(x["rid"], {}) for x in owner.get("services", [])]
    con = next((x for x in services if x.get("type") == "zigbee_connectivity"), {})
    summary["lights"].append(
        {
            "id": light["id"],
            "name": light.get("metadata", {}).get("name"),
            "product": owner.get("product_data", {}).get("product_name"),
            "model": owner.get("product_data", {}).get("model_id"),
            "connectivity": con.get("status"),
            "on": light.get("on", {}).get("on"),
            "brightness": light.get("dimming", {}).get("brightness"),
            "color_temperature": light.get("color_temperature"),
            "color": light.get("color"),
            "gradient": light.get("gradient"),
            "effects": light.get("effects"),
            "effects_v2": light.get("effects_v2"),
            "timed_effects": light.get("timed_effects"),
            "dynamics": light.get("dynamics"),
            "powerup": light.get("powerup"),
            "service_types": [x.get("type") for x in services],
        }
    )
for dev in devices:
    services = [by_id.get(x["rid"], {}) for x in dev.get("services", [])]
    if not any(x.get("type") == "light" for x in services):
        summary["accessories"].append(
            {
                "name": dev.get("metadata", {}).get("name"),
                "product": dev.get("product_data", {}).get("product_name"),
                "model": dev.get("product_data", {}).get("model_id"),
                "services": services,
            }
        )
summary["entertainment_configurations"] = [
    x for x in resources if x["type"] == "entertainment_configuration"
]
stream = {
    "duration_seconds": 8,
    "http_status": None,
    "content_type": None,
    "received_lines": [],
}
c = connection()
try:
    c.request(
        "GET",
        "/eventstream/clip/v2",
        headers={**headers, "Accept": "text/event-stream"},
    )
    r = c.getresponse()
    stream["http_status"] = r.status
    stream["content_type"] = r.getheader("Content-Type")
    deadline = time.monotonic() + 8
    if r.status == 200:
        while time.monotonic() < deadline:
            if c.sock:
                c.sock.settimeout(max(0.1, deadline - time.monotonic()))
            try:
                line = r.readline(256000)
            except TimeoutError:
                break
            if not line:
                break
            stream["received_lines"].append(
                line.decode("utf-8", errors="replace").rstrip()
            )
    else:
        stream["response_bytes"] = len(r.read())
finally:
    c.close()
summary["eventstream_test"] = stream
(root / "outputs/hue-capability-summary.json").write_text(
    json.dumps(summary, indent=2) + "\n"
)
print(
    json.dumps(
        {
            "inventory_http_status": 200,
            "resource_counts": counts,
            "rooms": summary["rooms"],
            "lights": [
                {
                    "name": x["name"],
                    "product": x["product"],
                    "model": x["model"],
                    "connectivity": x["connectivity"],
                    "capabilities": [
                        k
                        for k in [
                            "color_temperature",
                            "color",
                            "gradient",
                            "effects",
                            "effects_v2",
                            "timed_effects",
                            "powerup",
                        ]
                        if x.get(k) is not None
                    ],
                }
                for x in summary["lights"]
            ],
            "accessories": [
                {
                    "name": x["name"],
                    "product": x["product"],
                    "model": x["model"],
                    "service_types": [s.get("type") for s in x["services"]],
                }
                for x in summary["accessories"]
            ],
            "entertainment_areas": [
                {
                    "name": x.get("metadata", {}).get("name"),
                    "status": x.get("status"),
                    "channels": len(x.get("channels", [])),
                }
                for x in summary["entertainment_configurations"]
            ],
            "eventstream_test": stream,
        },
        indent=2,
    )
)
