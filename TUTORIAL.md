# Control a Purchased Tuya Power Strip from a PC — and Automate It

A step-by-step write-up of a method that works on an off-the-shelf Tuya plug board:
no key from the reseller, no firmware modification, no soldering, no subscription at
runtime. The result is a PC on the same Wi-Fi switching the outlets directly, with
scheduled on/off handled by cron or any script.

> Background: I bought a Tuya 5-outlet smart power strip (model `LW546`,
> 新国标五位智能插排 T1-U-HL), paired it with the phone app, and wanted the computer to
> switch it. The seller provided no local key, and the board's firmware is closed. The
> method below uses only the board's documented local protocol and the official Tuya
> cloud API to fetch the key that belongs to my own account.

## Why this works

Tuya Wi-Fi devices expose a **local LAN protocol** (TCP port 6668). Messages are
encrypted with a per-device AES key called the **local key**, which is generated when
the device is bound to your Tuya / Smart Life account. Because the device is yours,
Tuya's official cloud API will return that key to you.

With four pieces of information — **device ID, local key, LAN IP, protocol version** —
a library such as [tinytuya](https://github.com/jasonacox/tinytuya) can talk to the
board directly:

```
PC ── Wi-Fi/LAN ──> power strip (TCP 6668, encrypted with local key)
phone app ── internet ──> Tuya cloud ──> power strip
```

The phone app keeps working. The cloud is consulted **once**, to read the key; after
that, control is purely local.

## What you need

- A Tuya Wi-Fi power strip (or plug) already paired in the Smart Life / Tuya Smart app.
  Zigbee devices behind a gateway do not work this way.
- A PC on the same Wi-Fi / LAN as the strip.
- A free Tuya IoT Platform account: <https://iot.tuya.com>.
- Python 3.7+ and `tinytuya`.

Depending on your account and date, Tuya may require activating a free trial or a paid
API product for cloud calls. You only need **one successful call** to read the key;
local control keeps working after any trial expires.

## Part 1 — Get the device ID and local key (one-time, cloud)

1. **Pair the strip** in the Smart Life / Tuya Smart app and note the account's region
   (app → Settings → Account → Region).

2. **Create a cloud project** at <https://iot.tuya.com> → Cloud. Choose the **data
   center that matches the app region** (e.g. China Data Center). A mismatch is the
   most common reason devices do not appear.

3. **Link the app account**: inside the project, use *Link App Account* and scan the
   QR code with the phone app. This authorizes the project to read your devices.

4. **Find the board**: project → **Devices → Device List**. It should appear with
   status `Online`. Copy its **Device ID** (a ~20-character string).

5. **Read the key**: open **API Explorer → Device Management → Query Device Details**
   (`GET /v2.0/cloud/device/{device_id}`). Enter the device ID and run it. The JSON
   response contains:

   ```json
   "local_key": "<LOCAL_KEY>",
   "is_online": true
   ```

   That is the only secret you need. If you selected *Get Device State* instead, you
   will only see online/offline state — pick *Query Device Details*.

6. **Ignore the `ip` field** in that response. It is the public/WAN address Tuya sees,
   not the board's address on your LAN.

Treat the local key like a password: it grants full control of the strip on the LAN.
Do not publish it, and keep it out of version control.

## Part 2 — Find the LAN IP and protocol version

On the PC:

```bash
python3 -m pip install --user tinytuya
python3 -m tinytuya scan
```

The scan (about 20 seconds) prints something like:

```
Unknown v3.5 Device ... [Valid Broadcast]:
    Address = 192.168.1.50   Device ID = <DEVICE_ID> ...  Version = 3.5
```

Note the **Address** and **Version**. The `Local Key` column stays blank: the scan can
receive the device's broadcast but cannot know the key — that is why Part 1 exists.

If nothing is found: confirm the PC and strip are on the same subnet, that the strip
is powered, and that "AP/client isolation" is disabled (guest Wi-Fi often blocks
device-to-device traffic).

## Part 3 — First control

A minimal Python test:

```python
import tinytuya

DEVICE_ID = "<DEVICE_ID>"
LAN_IP    = "192.168.1.50"
LOCAL_KEY = "<LOCAL_KEY>"

d = tinytuya.Device(DEVICE_ID, LAN_IP, LOCAL_KEY, version=3.5)
print(d.status())        # read all data points (DPS)
d.set_value(1, True)     # turn DP 1 on
d.set_value(1, False)    # and off
```

`status()` returns the device's DPS map, e.g.:

```json
{"dps": {"1": false, "2": true, "3": true, "4": true, "9": 0, ...}}
```

On the strip used here, DPS **1–4 are the four relay switches**. Your model may use
different numbers; always read `status()` first.

### The small CLI used in this project

The repository includes `tuya.py`, which wraps the same calls:

```bash
python3 tuya.py status
python3 tuya.py on 1
python3 tuya.py off 1
python3 tuya.py toggle all
python3 tuya.py discover     # re-scan if the board's IP changes
```

It stores the four coordinates in `config.json`, reads the state back after each
write to confirm the board applied it, and exits non-zero on failure.

## Part 4 — Automate power on/off

Once Part 3 works, scheduling is ordinary shell work. Example with `cron`:

```cron
# turn everything on at 07:00, off at 23:30
0 7    * * *  /home/me/tuya/tuya-at.sh on all
30 23  * * *  /home/me/tuya/tuya-at.sh off all
```

A wrapper that self-heals the IP (DHCP can move the board):

```bash
#!/usr/bin/env bash
# tuya-at.sh
set -uo pipefail
cd "$(dirname "$0")"
python3 tuya.py "$@" || {
  python3 tuya.py discover || exit 1
  python3 tuya.py "$@"
}
```

Make it executable and test it by hand before trusting cron:

```bash
chmod +x tuya-at.sh
./tuya-at.sh status
```

`systemd` timers work equally well if you prefer them to cron. Any automation —
presence detection, a webhook, a monitoring script — can now call `tuya.py on/off`
and branch on the exit code.

**Safety:** automation should fail safe. Decide what "off" means for the load you
switch, stay within the strip's rated current, and test the schedule while you are
present.

## Pitfalls

| Symptom | Cause / fix |
|---|---|
| Device List is empty | Cloud project's data center does not match the app account's region |
| `Query Device Details` shows no key | You picked *Get Device State*; use *Query Device Details* |
| `status` cannot connect, but `discover` finds the board | LAN IP changed (DHCP); run `discover` |
| `discover` finds nothing | Different subnet / guest Wi-Fi with client isolation / strip offline |
| Key rejected (`904`-style error) | Re-pairing the strip in the app generates a **new** local key; fetch it again |
| Works from one PC but not another | Isolation, different subnet, firewall, or a stale config |
| Phone and PC disagree | Both can control it; last write wins. Read the state back |
| `python3 -m venv` fails on Debian/Ubuntu | `sudo apt install python3-venv`, or skip venv and use `pip install --user` |
| Cloud trial expired | You already have the key; local control does not need the cloud |

## Security notes

- The local key is the credential. Anyone who has it and is on the LAN can switch the
  device. Keep it in a mode-600 file, not in a repo or chat.
- LAN traffic is encrypted with the key; the PC does not need internet access.
- Use this only on devices you own or administer.

## Appendix — DPS map observed on this board

| DPS | Meaning |
|---|---|
| `1`–`4` | Relay switches for the four outlets |
| `9`–`12` | Appear to be the corresponding countdown timers (0 = off) |
| `38` | `"memory"` — power-on state setting |
| `40` | `"relay"` — relay mode setting |
| `41` | Unidentified (possibly USB or child lock); boolean |
| `42`, `44` | Opaque values |
| `status` | Full read; individual writes via `set_value(dp, value)` |

The strip is sold as a 5-position unit but reports only four relays; the fifth
outlet/USB may be always-on. DP numbers vary by model — always start from `status()`.

## Minimal checklist

1. Pair the strip in the app; note the region.
2. Create a cloud project in the matching data center; link the app account.
3. Device List → copy the Device ID.
4. API Explorer → Query Device Details → copy `local_key`.
5. `tinytuya scan` → note LAN IP and protocol version.
6. `status()` → identify switch DPS.
7. Wrap in a script/CLI; add `discover` for DHCP changes.
8. Schedule with cron or systemd; keep the key secret.
