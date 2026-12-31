"""Read accessory connectivity, button events and battery levels."""

import json

from check_hue import inventory

items, by_id, rooms, _ = inventory()

for dev in items:
    if dev["type"] != "device":
        continue
    services = [by_id.get(ref["rid"], {}) for ref in dev.get("services", [])]
    types = [s.get("type") for s in services]
    if "bridge" in types or "light" in types:
        continue
    print(
        "Accessory:",
        dev.get("metadata", {}).get("name"),
        dev.get("product_data", {}).get("product_name"),
        dev.get("product_data", {}).get("model_id"),
    )
    print("Services:", types)
    print(
        "Room membership:",
        [
            r["metadata"]["name"]
            for r in rooms
            if dev["id"] in {c["rid"] for c in r.get("children", [])}
        ],
    )
    for service in services:
        print(
            {
                k: service[k]
                for k in (
                    "type",
                    "metadata",
                    "status",
                    "power_state",
                    "button",
                    "relative_rotary",
                )
                if k in service
            }
        )
    ids = {dev["id"], *(r["rid"] for r in dev["services"])}
    for behavior in items:
        if behavior["type"] != "behavior_instance":
            continue
        if any(rid in json.dumps(behavior) for rid in ids):
            print(
                "Linked behavior:",
                behavior.get("metadata", {}).get("name"),
                behavior.get("enabled"),
                "room references:",
                [
                    r["metadata"]["name"]
                    for r in rooms
                    if r["id"] in json.dumps(behavior)
                ],
            )
