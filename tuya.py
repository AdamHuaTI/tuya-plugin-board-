#!/usr/bin/env python3
"""Local-network control for the Tuya smart power strip.

Talks to the device directly over Wi-Fi via Tinytuya (no cloud at runtime).
Device coordinates and the local key live in config.json.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import tinytuya

DEFAULT_CONFIG = Path(__file__).resolve().with_name("config.json")
DEFAULT_TIMEOUT = 5


class ConfigError(Exception):
    pass


def load_config(path):
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"config not found: {path}")
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path}: {exc}")
    missing = [k for k in ("device_id", "ip", "local_key") if not cfg.get(k)]
    if missing:
        raise ConfigError(f"{path} is missing: {', '.join(missing)}")
    return cfg


def save_config(path, cfg):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def connect(cfg, timeout=DEFAULT_TIMEOUT):
    version = float(cfg.get("version", 3.5))
    dev = tinytuya.Device(cfg["device_id"], cfg["ip"], cfg["local_key"], version=version)
    dev.set_version(version)
    dev.set_socketTimeout(timeout)
    return dev


def fail(message):
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(1)


def check_result(result, action):
    if isinstance(result, dict) and ("Error" in result or "Err" in result):
        msg = result.get("Error") or result.get("Payload") or "unknown error"
        hint = ""
        lowered = str(msg).lower()
        if any(word in lowered for word in ("network", "connect", "timeout", "unable")):
            hint = "\nhint: the board may have a new IP - run: python3 tuya.py discover"
        fail(f"{action} failed: {msg}{hint}")
    return result


def switches(cfg):
    configured = cfg.get("switches")
    if configured:
        return configured
    return [{"dp": i, "name": f"socket {i}"} for i in range(1, 5)]


def _norm(value):
    return value.strip().lower().replace(" ", "")


def resolve_switch(cfg, target):
    wanted = _norm(target)
    for sw in switches(cfg):
        if wanted in (_norm(sw["name"]), str(sw["dp"])):
            return sw
    known = ", ".join(f"{s['name']} ({s['dp']})" for s in switches(cfg))
    fail(f"unknown socket '{target}' - known: {known}, all")


def get_status(dev):
    return check_result(dev.status(), "status query")


def cmd_status(cfg, args):
    status = get_status(connect(cfg, args.timeout))
    if args.json:
        print(json.dumps(status, indent=2, ensure_ascii=False))
        return
    dps = status.get("dps", {})
    for sw in switches(cfg):
        state = "on" if dps.get(str(sw["dp"])) else "off"
        print(f"{sw['name']:<12} {state}")


def cmd_power(cfg, args, action):
    dev = connect(cfg, args.timeout)
    if args.target.strip().lower() == "all":
        targets = switches(cfg)
    else:
        targets = [resolve_switch(cfg, args.target)]

    current = get_status(dev).get("dps", {}) if action == "toggle" else {}
    intended = {}
    for sw in targets:
        value = not bool(current.get(str(sw["dp"]))) if action == "toggle" else action == "on"
        check_result(dev.set_value(int(sw["dp"]), value), f"set {sw['name']}")
        intended[sw["name"]] = (sw, value)

    def read_back():
        dps = get_status(dev).get("dps", {})
        return dps, [
            name
            for name, (sw, value) in intended.items()
            if bool(dps.get(str(sw["dp"]))) != value
        ]

    dps, mismatched = read_back()
    if mismatched:
        time.sleep(0.5)
        dps, mismatched = read_back()

    results = {
        name: bool(dps.get(str(sw["dp"]))) for name, (sw, _) in intended.items()
    }
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        for name, value in results.items():
            print(f"{name:<12} {'on' if value else 'off'}")
    if mismatched:
        fail(f"board did not apply: {', '.join(mismatched)}")


def cmd_set(cfg, args):
    try:
        value = json.loads(args.value)
    except json.JSONDecodeError:
        fail('value must be valid JSON, e.g. true, false, 60, or "memory"')
    result = check_result(
        connect(cfg, args.timeout).set_value(int(args.dp), value), f"set dp {args.dp}"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_discover(cfg, args):
    print("scanning the local network (about 20s)...", file=sys.stderr)
    found = tinytuya.deviceScan(verbose=False, poll=False) or {}
    match = None
    for ip, info in found.items():
        if info.get("gwId") == cfg["device_id"]:
            match = (info.get("ip") or ip, info)
            break

    if match is None:
        fail("board not found on this network - is it powered and on the same Wi-Fi?")

    new_ip, info = match
    old_ip = cfg["ip"]
    cfg["ip"] = new_ip
    if info.get("version"):
        cfg["version"] = float(info["version"])
    save_config(args.config, cfg)

    if args.json:
        print(json.dumps({"ip": new_ip, "version": cfg.get("version")}, indent=2))
    elif new_ip == old_ip:
        print(f"board found at {new_ip} (unchanged), protocol {cfg.get('version')}")
    else:
        print(f"board moved: {old_ip} -> {new_ip}, protocol {cfg.get('version')}")


def add_common_args(parser, hide=False):
    """Add --config/--timeout/--json so they work before or after the subcommand."""
    hidden = argparse.SUPPRESS
    parser.add_argument(
        "--config",
        type=Path,
        default=hidden if hide else DEFAULT_CONFIG,
        help=hidden if hide else "config file (default: config.json)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=hidden if hide else DEFAULT_TIMEOUT,
        help=hidden if hide else "socket timeout in seconds",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=hidden if hide else False,
        help=hidden if hide else "print raw JSON output",
    )


def build_parser():
    parser = argparse.ArgumentParser(
        description="Control a Tuya power strip over the local network."
    )
    add_common_args(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, help_text):
        p = sub.add_parser(name, help=help_text)
        add_common_args(p, hide=True)
        return p

    add("status", "show the on/off state of every socket")

    for name, help_text in (
        ("on", "turn a socket (or all) on"),
        ("off", "turn a socket (or all) off"),
        ("toggle", "flip a socket (or all)"),
    ):
        p = add(name, help_text)
        p.add_argument("target", help="socket name, DP number, or 'all'")

    p = add("set", "write an arbitrary data point")
    p.add_argument("dp", help="data point number")
    p.add_argument("value", help="JSON value, e.g. true, false, 60")

    add("discover", "re-scan the LAN and update the board's IP")
    return parser


def main():
    args = build_parser().parse_args()
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        fail(str(exc))

    if args.command == "status":
        cmd_status(cfg, args)
    elif args.command in ("on", "off", "toggle"):
        cmd_power(cfg, args, args.command)
    elif args.command == "set":
        cmd_set(cfg, args)
    elif args.command == "discover":
        cmd_discover(cfg, args)


if __name__ == "__main__":
    main()
