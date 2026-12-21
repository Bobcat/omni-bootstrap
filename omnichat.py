"""Machine file version 1 and the local OmniChat text profile."""

from dataclasses import dataclass
from ipaddress import ip_address, ip_network
import json
import re
from urllib.parse import urlsplit


FEATURES = {
    "voice": "ASR Pool and a voice activity detector environment",
    "web_search": "a protected search provider key",
    "sandbox_tools": "a compatible Sandbox Pool and client authorization",
    "temporary_chat": "a loopback LLM Pool and a local model",
}
DEFAULT_PORT = 8016
DEFAULT_POOL = "http://127.0.0.1:8011"
PROJECT = "/srv/projects/omni-chat"
ENVIRONMENT = "/etc/omni-chat/omni-chat.env"
DATABASE = "/var/lib/omni-chat/chats.sqlite3"
UNIT = "omni-chat.service"
UNIT_PATH = f"/etc/systemd/system/{UNIT}"
PRIVATE_NETWORKS = tuple(map(ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")))


class InvalidSelection(ValueError):
    """Only fixed messages may reach the terminal."""


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise InvalidSelection("Remove duplicate keys from the machine file.")
        result[key] = value
    return result


def _object(value, allowed, name):
    if not isinstance(value, dict) or value.keys() - set(allowed):
        raise InvalidSelection(f"Expected an object with supported keys in {name}.")
    return value


def _endpoint(value):
    if not isinstance(value, str) or not re.fullmatch(r"https?://[a-fA-F0-9.:\[\]]+/?", value):
        raise InvalidSelection("Use an HTTP(S) URL with a loopback or private IP without credentials or a path.")
    try:
        url = urlsplit(value)
        address = ip_address(url.hostname)
        port = url.port
    except ValueError:
        raise InvalidSelection("Check the LLM Pool address and port.") from None
    if not port or url.netloc != (f"[{address}]:{port}" if address.version == 6 else f"{address}:{port}"):
        raise InvalidSelection("Use a canonical IP address and an explicit LLM Pool port.")
    if str(address) not in ("127.0.0.1", "::1") and not any(address in net for net in PRIVATE_NETWORKS):
        raise InvalidSelection("Use loopback or an operator-protected private LLM Pool address.")
    return value.rstrip("/")


@dataclass(frozen=True)
class Selection:
    package_mode: str
    port: int
    model: str
    pool: str
    features: tuple[str, ...]

    @property
    def loopback(self):
        return urlsplit(self.pool).hostname in ("127.0.0.1", "::1")


def parse_machine(raw: str) -> Selection | None:
    try:
        data = json.loads(raw, object_pairs_hook=_unique)
    except InvalidSelection:
        raise
    except (ValueError, RecursionError):
        raise InvalidSelection("The machine file must contain valid JSON.") from None
    _object(data, ("schema_version", "package_mode", "services", "endpoints"), "the machine file")
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise InvalidSelection("Only schema_version 1 is supported.")
    mode = data.get("package_mode", "check")
    if mode not in ("check", "fresh"):
        raise InvalidSelection("package_mode must be check or fresh.")
    services = _object(data.get("services"), ("omni-chat",), "services")
    endpoints = _object(data.get("endpoints", {}), ("llm-pool",), "endpoints")
    pool = _endpoint(endpoints["llm-pool"]) if "llm-pool" in endpoints else ""
    if not services:
        return None

    chat = _object(services["omni-chat"], ("port", "model", "features"), "omni-chat")
    port = chat.get("port")
    if type(port) is not int or not 1024 <= port <= 65535:
        raise InvalidSelection("Choose an unprivileged OmniChat port from 1024 to 65535.")
    if pool and urlsplit(pool).hostname == "127.0.0.1" and urlsplit(pool).port == port:
        raise InvalidSelection("OmniChat and its LLM Pool cannot share the same listener.")
    model = chat.get("model", "")
    if not isinstance(model, str) or (model and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,255}", model)):
        raise InvalidSelection("Check the model ID. Use an alphanumeric first character and at most 256 characters.")
    features = _object(chat.get("features"), FEATURES, "features")
    if any(type(features.get(key)) is not bool for key in FEATURES):
        raise InvalidSelection("Explicitly select true or false for each OmniChat feature.")
    selected = tuple(name for name in FEATURES if features[name])
    result = Selection(mode, port, model, pool, selected)
    if "temporary_chat" in selected and pool and not result.loopback:
        raise InvalidSelection("Temporary Chat requires LLM Pool at 127.0.0.1 or ::1.")
    return result


def preview_files(chat: Selection) -> dict[str, str]:
    """Show the files for a fresh checkout with the current project defaults."""
    if not chat.pool or not chat.model or chat.features:
        raise InvalidSelection("The text chat profile requires a pool, a model and no extra features.")
    files = {
        ENVIRONMENT: (
            f"OMNICHAT_LLM_POOL_URL={chat.pool}\n"
            f"OMNICHAT_MODEL={chat.model}\n"
            f"OMNICHAT_CHAT_DB={DATABASE}\n"
        ),
        UNIT_PATH: f"""[Unit]
Description=OmniChat

[Service]
User=omni-chat
Group=omni-chat
WorkingDirectory={PROJECT}
EnvironmentFile={ENVIRONMENT}
ExecStart={PROJECT}/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port {chat.port} --no-proxy-headers
StateDirectory=omni-chat
StateDirectoryMode=0700
ProtectHome=yes
ProtectSystem=strict
NoNewPrivileges=yes
PrivateTmp=yes
UMask=0077

[Install]
WantedBy=multi-user.target
""",
    }
    if chat.port != DEFAULT_PORT:
        files[f"{PROJECT}/config/local.json"] = json.dumps({"loopback_port": chat.port}, indent=2) + "\n"
    return files
