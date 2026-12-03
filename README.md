# Tuya Power Strip — Local Control

Control a Tuya smart power strip (`LW546`, 电亿秒新国标五位智能插排 T1-U-HL) from a PC over the
same Wi-Fi. Commands go straight to the board using Tuya's local protocol — no cloud,
no internet, no Tuya account needed at runtime.

```
$ python3 tuya.py status
socket 1     off
socket 2     on
socket 3     on
socket 4     on
```

## What a new PC needs

| Requirement | Notes |
|---|---|
| Python 3.7+ | Tested on 3.10. Windows: python.org installer; Linux: `sudo apt install python3`; macOS: Homebrew `python3` |
| `tinytuya` package | `python3 -m pip install --user tinytuya` (Windows: `py -m pip install --user tinytuya`) |
| Same LAN as the board | Same subnet; **AP/client isolation must be off** (guest Wi-Fi often blocks this) |
| `config.json` from the owner | Contains the device ID, LAN IP, and local key — copy it securely |

No static IP is required; the board's address is rediscovered on demand.

## Setup on a new PC

1. Install Python 3 and tinytuya:

   ```bash
   python3 -m pip install --user tinytuya
   ```

2. Copy `tuya.py` and `config.json` from the working machine (SSH, USB stick, or
   `scp`):

   ```bash
   scp ht@working-pc:/home/ht/tuya_tool/{tuya.py,config.json} .
   ```

   Windows: use WinSCP or a USB stick; PowerShell also has `scp`.

3. Protect the key file:

   ```bash
   chmod 600 config.json          # Linux / macOS
   ```

4. Verify:

   ```bash
   python3 tuya.py status
   ```

That's it. The default config path is the `config.json` sitting next to `tuya.py`, so
the tool works from any directory.

## Commands

```bash
python3 tuya.py status                  # state of all sockets
python3 tuya.py status --json           # full raw DPS payload
python3 tuya.py on 1                    # turn socket 1 on
python3 tuya.py on socket1              # same, by name
python3 tuya.py off 2                   # turn socket 2 off
python3 tuya.py toggle all              # flip every socket
python3 tuya.py set 9 60                # write an arbitrary data point (value is JSON)
python3 tuya.py discover                # ~20s scan; fixes the board's IP after DHCP changes
python3 tuya.py --help
```

- Socket arguments accept the configured **name** (case/space-insensitive), the **DP
  number**, or `all`.
- `--json`, `--config PATH`, and `--timeout SECONDS` may be used before or after the
  subcommand.
- Power commands read the state back after writing and exit non-zero if the board did
  not apply the change.

### Examples for scripts

```bash
python3 tuya.py --json status | jq '.dps["1"]'
python3 tuya.py on 3 && logger "tuya socket 3 on"
```

## Configuration (`config.json`)

```json
{
  "device_id": "<DEVICE_ID>",
  "ip": "192.168.1.50",
  "local_key": "<LOCAL_KEY>",
  "version": 3.5,
  "switches": [
    {"dp": 1, "name": "socket 1"},
    {"dp": 2, "name": "socket 2"},
    {"dp": 3, "name": "socket 3"},
    {"dp": 4, "name": "socket 4"}
  ]
}
```

- `switches` defines what the CLI calls "socket 1", etc. Rename freely, e.g.
  `{"dp": 2, "name": "router"}`.
- `ip` and `version` are updated automatically by `discover`.
- The local key is a per-device secret. **Never share `config.json` or commit it.**
  It is listed in `.gitignore`.

## Recovering or rebuilding `config.json`

If the key is lost (or the board is re-paired in the Smart Life app, which rotates
the key):

1. Sign in at <https://iot.tuya.com> and open your **Cloud project**. Use the data
   center that matches the app account's region (China Data Center for this board).
2. Confirm the board is listed under **Devices** and shows `Online`.
3. Open **API Explorer → Device Management → Query Device Details**, enter the
   device ID, and run it.
4. Copy `result.local_key` into `config.json`.
5. Find the LAN IP and protocol version:

   ```bash
   python3 -m tinytuya scan
   ```

   Ignore the `ip` returned by the cloud API — it is the public/WAN address, not the
   board's LAN address.

Then set `device_id`, `ip`, `local_key`, and `version` in `config.json` and test with
`python3 tuya.py status`.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `status failed: … Network Error / Unable to connect` | Board is offline or its IP changed → `python3 tuya.py discover` |
| `discover` finds nothing | PC on a different network/subnet, guest Wi-Fi with client isolation, or board powered off |
| `… key / 904` style error | Local key is wrong or was rotated by re-pairing → re-fetch it (above) |
| Works on one PC, not another | AP/client isolation, different subnet, firewall, or a stale `config.json` |
| Readback disagrees with what you just set | Another client (phone app, second PC) changed it at the same time; last write wins |
| `python3 -m venv` fails with `ensurepip is not available` | Debian/Ubuntu: `sudo apt install python3-venv`, or skip venv and use `pip install --user` |
| `python3 -m tinytuya` not found | `tinytuya` isn't installed: `python3 -m pip install --user tinytuya` |

## How it works

- The CLI (`tuya.py`) uses `tinytuya.Device` with protocol **3.5** and connects to the
  board at `<LAN IP>:6668` for one short session per command.
- Device state is exchanged as DPS (`data points`). DPs `1`–`4` are the four relay
  switches; `9`–`12` appear to be their countdown timers; `38`, `40`, `41`, `42`, `44`
  are settings or opaque values.
- The board is sold as a 5-position strip but reports only 4 relays; the fifth
  outlet/USB may be always-on. DP `41` is unidentified (possibly USB or child lock).
- `discover` broadcasts on the LAN, matches the board by device ID, and writes the
  current IP/version back to `config.json`.
- Payloads are encrypted with the device's local key; no traffic leaves the LAN.

## Files

| File | Purpose |
|---|---|
| `tuya.py` | The CLI |
| `config.json` | Device coordinates + local key (secret; not tracked) |
| `README.md` | Setup and command reference for this tool |
| `TUTORIAL.md` | Shareable, secret-free write-up of the whole method (key extraction → automation) |
| `CLAUDE.md` | Architecture notes for AI-assisted development |
| `.gitignore` | Keeps `config.json` and scan artifacts out of version control |
