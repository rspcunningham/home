"""Check the paired bridge and list its light services."""

import hashlib
import http.client
import json
import ssl
import sys

from hue_pair import load_credentials


def inventory():
    creds = load_credentials()
    host = creds["hostname"]
    conn = http.client.HTTPSConnection(
        host, timeout=6, context=ssl._create_unverified_context()
    )
    try:
        conn.connect()
        if (
            hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
            != creds["certificate_sha256"]
        ):
            sys.exit("Certificate differs from original, no key sent")
        print("Verified original bridge certificate")
        conn.request(
            "GET",
            "/clip/v2/resource",
            headers={"hue-application-key": creds["application_key"]},
        )
        res = conn.getresponse()
        print("Authenticated inventory HTTP", res.status)
        if res.status != 200:
            sys.exit(1)
        result = json.loads(res.read())
        if result.get("errors"):
            sys.exit("Inventory returned API errors")
        items = result["data"]
        print(
            "Bridge ID confirmed:",
            any(
                i.get("type") == "bridge"
                and i.get("bridge_id", "").upper() == creds["bridge_id"].upper()
                for i in items
            ),
        )
        by_id = {i["id"]: i for i in items}
        lights = [i for i in items if i.get("type") == "light"]
        rooms = [i for i in items if i.get("type") == "room"]
        print("Rooms:", len(rooms), "Light services:", len(lights))
        for light in lights:
            product = (
                by_id.get(light["owner"]["rid"], {})
                .get("product_data", {})
                .get("product_name")
            )
            print(light.get("metadata", {}).get("name", "").strip(), product)
    except OSError as e:
        sys.exit(f"Network error {type(e).__name__}: {e.strerror or str(e)}")
    finally:
        conn.close()
    return items, by_id, rooms, creds


if __name__ == "__main__":
    inventory()
