# Home

Python scripts for a Philips Hue Bridge on the local network. They use the Python 3.10+ standard library.

## Connect

If you already have a pairing file from these scripts, point `HUE_CREDENTIALS` at it or keep it as `hue-credentials.local.json` in the repository root. The file contains private keys. Keep it out of Git.

For first pairing, set `HUE_HOST` to the bridge hostname or IP, `HUE_BRIDGE_ID` to its ID and `HUE_CERT_SHA256` to its verified TLS certificate fingerprint in hexadecimal. Run `python3 scripts/hue_pair.py --wait 120` and press the physical link button. The script checks the bridge identity before registering.

## Read the bridge

Run from the repository root.

| Command | Result |
| --- | --- |
| `python3 scripts/check_hue.py` | Checks the certificate and reads the light list. |
| `python3 scripts/hue_inventory.py` | Saves device capabilities and samples the event stream for eight seconds. |
| `python3 scripts/check_switch.py` | Lists accessory status, battery levels and recent button events. |
| `python3 scripts/read_dimmer.py` | Reads the button assignments for a setup with one RWL022 dimmer. |

Local reports go in `outputs/`. They can include device identifiers and room names.

## Live light test

**Running `python3 scripts/bedroom_blue_test.py` changes real lights.** It expects a room named Bedroom with three color lights. It saves their state, turns them blue for five seconds, then attempts to restore them and checks the result. If the process stops or the network drops, the starting state is in `outputs/bedroom-before-blue.json`.
