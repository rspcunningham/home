"""Print the active RWL022 dimmer mapping with names for rooms and scenes."""

import hashlib
import http.client
import json
import pathlib
import re
import ssl

from check_hue import inventory

items, by_id, _, creds = inventory()
(dev,) = [
    x
    for x in items
    if x["type"] == "device" and x.get("product_data", {}).get("model_id") == "RWL022"
]
ids = {dev["id"]} | {s["rid"] for s in dev["services"]}
names = {}
for i in items:
    if i.get("metadata", {}).get("name"):
        names[i["id"]] = i["type"] + " " + i["metadata"]["name"]
    if i["type"] == "button" and i["id"] in ids:
        names[i["id"]] = "button " + str(i["metadata"]["control_id"])
    if i["type"] == "bridge_home":
        names[i["id"]] = "Whole home"
for i in items:
    if i["type"] == "grouped_light":
        names[i["id"]] = "group " + names.get(i.get("owner", {}).get("rid"), "unknown")
    if i["type"] == "scene":
        names[i["id"]] += " (" + names.get(i.get("group", {}).get("rid"), "") + ")"


def readable(v):
    return re.sub(
        r"[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}",
        lambda m: names.get(m[0], "id..." + m[0][-4:]),
        json.dumps(v, indent=2),
    )


for b in items:
    if b["type"] != "behavior_instance" or not any(s in json.dumps(b) for s in ids):
        continue
    print(readable(b))
    sid = b["script_id"]
    script = by_id[sid]
    print("Script fields", list(script))
    print(readable({k: v for k, v in script.items() if "schema" not in k})[:2800])
    if not script.get("configuration_schema"):
        assert re.fullmatch("[0-9a-f-]{36}", sid)
        c = http.client.HTTPSConnection(
            creds["hostname"], timeout=5, context=ssl._create_unverified_context()
        )
        try:
            c.connect()
            if (
                hashlib.sha256(c.sock.getpeercert(binary_form=True)).hexdigest()
                != creds["certificate_sha256"]
            ):
                raise SystemExit("Mismatch")
            c.request(
                "GET",
                "/clip/v2/resource/behavior_script/" + sid,
                headers={"hue-application-key": creds["application_key"]},
            )
            r = c.getresponse()
            print("Script HTTP", r.status)
            if r.status == 200:
                script = json.loads(r.read())["data"][0]
                print("Script detail fields", list(script))
        finally:
            c.close()
    print("Schema size", len(json.dumps(script)))
    output = pathlib.Path(__file__).resolve().parents[1] / "outputs"
    output.mkdir(mode=0o700, exist_ok=True)
    (output / "switch-schema.json").write_text(readable(script))
