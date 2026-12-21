#!/usr/bin/python3 -EBS
"""Preview an OmniChat installation without changing the machine."""

import argparse
import json
import os
from pathlib import Path
import stat
import sys

sys.dont_write_bytecode = True

from host import Check, exit_status, inspect_host
from omnichat import DEFAULT_POOL, DEFAULT_PORT, FEATURES, InvalidSelection, parse_machine, preview_files


MAX_MACHINE_BYTES = 64 * 1024


def read_machine(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise InvalidSelection("Choose a regular machine file.")
        raw = stream.read(MAX_MACHINE_BYTES + 1)
        if len(raw) > MAX_MACHINE_BYTES:
            raise InvalidSelection(f"The machine file exceeds {MAX_MACHINE_BYTES // 1024} KiB.")
        return raw.decode("utf-8")


def ask(prompt, default=""):
    suffix = f" [{default}]" if default else ""
    return input(prompt + suffix + " ").strip() or default


def interactive():
    if not sys.stdin.isatty():
        raise InvalidSelection("Supply --machine FILE when running without a terminal.")
    service = ask("Prepare local OmniChat text chat? (y/n)", "y").lower()
    if service == "n":
        return None
    if service != "y":
        raise InvalidSelection("Choose y or n.")
    port = ask("OmniChat port", str(DEFAULT_PORT))
    if not port.isdecimal() or len(port) > 5:
        raise InvalidSelection("Enter a numeric port.")
    pool = ask("LLM Pool URL", DEFAULT_POOL)
    model = ask("LLM Pool model ID")
    mode = ask("Package policy (check/fresh)", "check")
    print("Optional features are outside this first text profile. Their setup will be skipped.")
    return parse_machine(json.dumps({
        "schema_version": 1,
        "package_mode": mode,
        "services": {"omni-chat": {
            "port": int(port), "model": model, "features": dict.fromkeys(FEATURES, False),
        }},
        "endpoints": {"llm-pool": pool},
    }))


def plan(chat, show_files):
    if chat is None:
        print("No services selected. No changes.")
        return 0
    checks = inspect_host(chat)
    if not chat.model:
        checks.append(Check("model", "Specify the LLM Pool model ID.", 4))
    if not chat.pool:
        checks.append(Check("pool", "Supply the llm-pool endpoint.", 4))
    elif not chat.loopback:
        checks.append(Check("transport", "Confirm the private route is protected. "
                           "OmniChat sends no authorization header to LLM Pool."))
    for name in chat.features:
        checks.append(Check(name, f"Setup not supported yet. Requires {FEATURES[name]}.", 4))
    skipped = [key for key in FEATURES if key not in chat.features]
    if skipped:
        checks.append(Check("features", "Skip setup for " + ", ".join(skipped) + "."))

    status = exit_status(checks)
    print("OmniChat · read-only installation plan")
    print(f"  Local URL       http://127.0.0.1:{chat.port}")
    print(f"  LLM Pool        {chat.pool or 'missing'}")
    print(f"  Model           {chat.model or 'missing'}")
    print(f"  Requested mode  {chat.package_mode}")
    print()
    labels = {0: "plan", 1: "blocked", 2: "unknown", 3: "cutover", 4: "missing"}
    for check in checks:
        print(f"  {labels[check.status]:8} {check.name:15} {check.message}")
    print("\n  Protected checks, Git access and live model availability remain unverified.")
    if show_files and status in (0, 3):
        print("\nProposed files for a new checkout with the current project defaults")
        for path, content in preview_files(chat).items():
            print(f"\n--- {path} ---\n{content}", end="")
    print(f"\nExit status {status}. No changes made.")
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("command", choices=["plan"])
    parser.add_argument("--machine", type=Path, help="version 1 JSON file (prompts in a terminal if omitted)")
    parser.add_argument("--show-files", action="store_true", help="preview the proposed configuration and unit")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run setup.py as an ordinary user without sudo.")
    try:
        chat = parse_machine(read_machine(args.machine)) if args.machine else interactive()
        return plan(chat, args.show_files)
    except InvalidSelection as error:
        parser.error(str(error))
    except (OSError, UnicodeError):
        parser.error("Cannot read the selection. Use a readable UTF-8 machine file.")
    except (EOFError, KeyboardInterrupt):
        parser.error("Selection cancelled. No changes made.")


if __name__ == "__main__":
    sys.exit(main())
