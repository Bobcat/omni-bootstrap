"""Read local Ubuntu metadata. Never contact systemd, NSS or a listener."""

from dataclasses import dataclass
from functools import partial
import os
from pathlib import Path
import re
import stat

from omnichat import DATABASE, ENVIRONMENT, PROJECT, UNIT, UNIT_PATH, Selection


SYSTEM_UNIT_DIRS = (
    "etc/systemd/system.control", "run/systemd/system.control",
    "run/systemd/transient", "run/systemd/generator.early",
    "etc/systemd/system", "run/systemd/system", "run/systemd/generator",
    "usr/local/lib/systemd/system", "usr/lib/systemd/system", "run/systemd/generator.late",
)
PACKAGES = ("git", "python3-venv")
SYSTEM_UID = 0


@dataclass(frozen=True)
class Check:
    name: str
    message: str
    status: int = 0


def exit_status(checks):
    return next((code for code in (1, 2, 4, 3) if any(c.status == code for c in checks)), 0)


def _installed_packages(root):
    installed = set()
    with (root / "var/lib/dpkg/status").open("rb") as stream:
        package = b""
        for line in stream:
            if line.startswith(b"Package: "):
                package = line[9:].strip()
            elif line.rstrip() in (b"Status: install ok installed", b"Status: hold ok installed"):
                installed.add(package)
            elif line == b"\n":
                package = b""
    return installed


def _occupied_paths(root):
    for target in (PROJECT, str(Path(ENVIRONMENT).parent), str(Path(DATABASE).parent),
                   "/var/lib/omni-bootstrap/omni-chat.json"):
        current = root
        for part in Path(target).parts[1:]:
            current /= part
            try:
                info = current.lstat()
            except FileNotFoundError:
                break
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != SYSTEM_UID or info.st_mode & 0o022:
                yield Check("paths", f"Preserve {target}. Existing or unsafe path component.", 1)
                break
        else:
            yield Check("paths", f"Preserve existing {target}. Ownership requires verification.", 1)


def _unit_conflict(root):
    for directory in SYSTEM_UNIT_DIRS:
        path = root / directory
        try:
            entries = list(path.iterdir())
        except FileNotFoundError:
            continue
        for entry in entries:
            if entry.name in (UNIT, "omni-chat.socket", "omni-chat.timer", UNIT + ".d",
                              "omni-.service.d", "service.d"):
                return True
            if entry.is_symlink() and Path(os.readlink(entry)).name == UNIT:
                return True
            if entry.name.endswith((".wants", ".requires", ".upholds")) and entry.is_dir():
                for link in entry.iterdir():
                    if link.name == UNIT or (link.is_symlink() and Path(os.readlink(link)).name == UNIT):
                        return True
    return False


def _sockets(proc, port):
    # /proc/net/tcp uses little-endian IPv4 on the supported x86-64 hosts.
    for table in ("tcp", "tcp6"):
        try:
            rows = (proc / "net" / table).read_text().splitlines()
        except FileNotFoundError:
            if table == "tcp6":
                continue
            raise
        if not rows or "local_address" not in rows[0] or "inode" not in rows[0]:
            raise ValueError("unrecognized socket table")
        for row in rows[1:]:
            fields = row.split()
            if len(fields) < 10:
                raise ValueError("incomplete socket row")
            address, number = fields[1].split(":")
            if fields[3] != "0A" or int(number, 16) != port:
                continue
            if address in ("00000000", "0100007F", "0" * 32, "0000000000000000FFFF00000100007F"):
                yield address, int(fields[7]), int(fields[9])


def _user_service_holds(proc, port, inode):
    uid = os.getuid()
    prefix = f"0::/user.slice/user-{uid}.slice/user@{uid}.service/"
    names = (UNIT, f"omni-chat-{port}.service")
    for process in proc.iterdir():
        if not process.name.isdecimal():
            continue
        try:
            if process.stat().st_uid != uid:
                continue
            group = (process / "cgroup").read_text().strip()
            if not group.startswith(prefix) or group.rsplit("/", 1)[-1] not in names:
                continue
            for fd in (process / "fd").iterdir():
                if os.readlink(fd) == f"socket:[{inode}]":
                    return True
        except (OSError, UnicodeError):
            # A process may exit or hide its descriptors during inspection.
            continue
    return False


def _existing_deployment(proc):
    # A user service may be running on another port than the one requested.
    service = re.compile(r"/(?:omni-chat(?:-\d+)?|(?:sandbox|llm|asr|tts|image|video)-pool)\.service$")
    for process in proc.iterdir():
        if process.name.isdecimal():
            try:
                if service.search((process / "cgroup").read_text().strip()):
                    return True
            except (FileNotFoundError, ProcessLookupError):
                continue
    return False


def _listener(root, *, port):
    proc = root / "proc"
    listeners = list(_sockets(proc, port))
    if not listeners:
        return Check("listener", f"No conflicting TCP listener observed for 127.0.0.1:{port}.")
    if len(listeners) == 1:
        address, uid, inode = listeners[0]
        if (address == "0100007F" and uid == os.getuid() and inode
                and _user_service_holds(proc, port, inode)):
            return Check("listener", f"Existing OmniChat user service holds port {port}. "
                         "Leave it running until cutover.", 3)
    return Check("listener", f"Possible conflict on port {port}. Identify the listener before activation.", 2)


def _system(root):
    release = {}
    for line in (root / "etc/os-release").read_text().splitlines():
        key, _, value = line.partition("=")
        release[key] = value.strip('"')
    if release.get("ID") != "ubuntu" or release.get("VERSION_ID") != "24.04" or os.uname().machine != "x86_64":
        return Check("platform", "This profile requires Ubuntu 24.04 on x86-64.", 4)
    disk = os.statvfs(next(p for p in (root / "srv/projects", root / "srv", root) if p.is_dir()))
    free = disk.f_bavail * disk.f_frsize / (1024 ** 3)
    return Check("platform", f"Ubuntu 24.04 x86-64. {free:.1f} GiB available for the checkout.")


def _account(root):
    for filename in ("etc/passwd", "etc/group"):
        with (root / filename).open("rb") as stream:
            if any(row.startswith(b"omni-chat:") for row in stream):
                return Check("account", "Preserve the existing omni-chat account or group. "
                             "Do not adopt it by name.", 1)
    return Check("account", "Create the omni-chat system user and group without login or sudo.")


def inspect_host(chat: Selection, root=Path("/")) -> list[Check]:
    checks = []
    for name, inspect in (("platform", _system), ("account", _account),
                          ("listener", partial(_listener, port=chat.port))):
        try:
            checks.append(inspect(root))
        except (OSError, ValueError):
            checks.append(Check(name, "Local state is unknown. Inspection was incomplete.", 2))
    try:
        checks.extend(_occupied_paths(root))
        if _unit_conflict(root):
            checks.append(Check("unit", "Preserve existing system unit, drop-in or activation link.", 1))
    except OSError:
        checks.append(Check("paths", "Cannot rule out a path or unit conflict.", 2))

    fresh = chat.package_mode == "fresh" and not exit_status(checks)
    if fresh:
        try:
            fresh = not _existing_deployment(root / "proc")
        except (OSError, UnicodeError):
            fresh = False
    if chat.package_mode == "fresh" and not fresh:
        checks.append(Check("package_policy", "Use check only. An existing deployment or conflict "
                            "cannot be ruled out."))
    try:
        installed = _installed_packages(root)
    except OSError:
        checks.append(Check("packages", "Cannot read the local package database.", 2))
    else:
        missing = [p for p in PACKAGES if p.encode() not in installed]
        if missing:
            action = ("Review an add-only APT simulation before installation." if fresh
                      else "Use separate package maintenance. Leave APT unchanged.")
            checks.append(Check("packages", f"Missing {', '.join(missing)}. {action}", 4))
        else:
            checks.append(Check("packages", "git and python3-venv installed. No APT changes needed."))
    if not any(c.status == 1 or (c.name == "paths" and c.status == 2) for c in checks):
        checks.append(Check("checkout", f"Clone Bobcat/omni-chat into {PROJECT} as the administrator. "
                            "Build .venv and check the pinned realtime-asr-engine dependency."))
        checks.append(Check("configuration", f"Prepare {ENVIRONMENT}. Reserve {DATABASE} for first start."))
        checks.append(Check("unit", f"Prepare {UNIT_PATH}. Leave it stopped and disabled."))
    return checks
