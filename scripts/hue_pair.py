"""Pair once with the discovered Hue bridge; retain both keys locally.

Pairing requires a press of the physical link button. This script never
revokes credentials or changes lights. Existing credentials are always reused.
"""

import argparse
import hashlib
import http.client
import json
import os
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(
    os.environ.get("HUE_CREDENTIALS", ROOT / "hue-credentials.local.json")
).expanduser()


def load_credentials():
    if not STORE.is_file():
        raise SystemExit(
            "No saved credentials. Set HUE_CREDENTIALS or follow the pairing instructions in README.md."
        )
    saved = json.loads(STORE.read_text())
    if not all(
        saved.get(k)
        for k in ("hostname", "bridge_id", "certificate_sha256", "application_key")
    ):
        raise SystemExit(
            "Incomplete credential file. Check the pairing record before continuing."
        )
    return saved


def pair_once():
    if STORE.exists():
        saved = json.loads(STORE.read_text())
        if saved.get("application_key") and saved.get("client_key"):
            print(
                "Both keys already saved. Reusing registration; no pairing request sent."
            )
            return
        raise SystemExit(
            "An incomplete pairing record exists. Inspect it before retrying."
        )

    try:
        HOST = os.environ["HUE_HOST"]
        BRIDGE_ID = os.environ["HUE_BRIDGE_ID"].upper()
        FINGERPRINT = os.environ["HUE_CERT_SHA256"].lower().replace(":", "")
    except KeyError as e:
        raise SystemExit(
            f"Missing {e.args[0]}. See README.md for pairing instructions."
        ) from e

    conn = http.client.HTTPSConnection(
        HOST, timeout=8, context=ssl._create_unverified_context()
    )
    try:
        conn.connect()
        actual = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if actual != FINGERPRINT:
            raise SystemExit("Bridge certificate changed. Re-discover before pairing.")
        conn.request("GET", "/api/config")
        response = conn.getresponse()
        info = json.loads(response.read())
        if response.status != 200 or info.get("bridgeid") != BRIDGE_ID:
            raise SystemExit("Bridge identity check failed; no pairing request sent.")
    finally:
        conn.close()

    STORE.parent.mkdir(mode=0o700, exist_ok=True)
    record = {
        "status": "pairing_pending",
        "bridge_id": BRIDGE_ID,
        "hostname": HOST,
        "certificate_sha256": FINGERPRINT,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "retention": "Keep for future interface. Do not revoke.",
    }
    fd = os.open(STORE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as output:
        json.dump(record, output, indent=2)
        output.flush()
        os.fsync(output.fileno())
        conn = http.client.HTTPSConnection(
            HOST, timeout=8, context=ssl._create_unverified_context()
        )
        try:
            conn.connect()
            actual = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
            if actual != FINGERPRINT:
                STORE.unlink()
                raise SystemExit("Bridge certificate changed; no pairing request sent.")
            conn.request(
                "POST",
                "/api",
                body=json.dumps(
                    {"devicetype": "home#python", "generateclientkey": True}
                ),
                headers={"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            result = json.loads(response.read())
            if not isinstance(result, list) or not result:
                raise SystemExit(
                    "Unexpected pairing response. Pending record retained; do not retry blindly."
                )
            error = result[0].get("error")
            if error:
                STORE.unlink()
                if error.get("type") == 101:
                    raise SystemExit(
                        "Link button not pressed recently. Press it once, then run again."
                    )
                raise SystemExit(
                    "Bridge rejected pairing (error type {}).".format(error.get("type"))
                )
            success = result[0].get("success", {})
            if not success.get("username"):
                raise SystemExit(
                    "No application key returned. Pending record retained."
                )
            record.update(
                status="paired",
                application_key=success["username"],
                client_key=success.get("clientkey"),
            )
            output.seek(0)
            output.truncate()
            json.dump(record, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        finally:
            conn.close()
    print(
        "Application key saved. Streaming key saved: {}. Credential retained; no lights changed.".format(
            bool(record.get("client_key"))
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--wait",
        type=float,
        default=0,
        help="Seconds to wait for the physical link button",
    )
    args = parser.parse_args()
    deadline = time.monotonic() + max(0, args.wait)
    while True:
        try:
            pair_once()
            return
        except SystemExit as error:
            if (
                "Link button not pressed recently." not in str(error)
                or time.monotonic() >= deadline
            ):
                raise
            time.sleep(min(2, max(0, deadline - time.monotonic())))


if __name__ == "__main__":
    main()
