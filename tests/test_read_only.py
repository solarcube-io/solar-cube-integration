"""Home Assistant is read-only toward InfluxDB, OpenEMS and hems_agent.

The integration only runs Flux queries and lists buckets. On a Solar Cube device
it gets a read-only InfluxDB token, so a write would be refused there anyway;
these checks keep one from being written in the first place. They scan the
shipped package: the Python code, and the cards, dashboards and tools.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from influxdb_client import BucketsApi, InfluxDBClient

PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "solar_cube"
PYTHON_FILES = sorted(
    p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts
)
OTHER_FILES = sorted(
    p
    for p in PACKAGE.rglob("*")
    if p.is_file()
    and p.suffix in {".js", ".yaml", ".yml", ".json", ".sh"}
    and "__pycache__" not in p.parts
)


def _public_methods(cls: type) -> set[str]:
    return {n for n in dir(cls) if not n.startswith("_") and callable(getattr(cls, n))}


# The client APIs the integration uses: Flux queries and the bucket list.
READ_CLIENT_APIS = {"query_api", "buckets_api"}
# Every other API of the installed client (write_api, delete_api, tasks_api,
# authorizations_api, ...), so that one a later client version adds is covered.
FORBIDDEN_CLIENT_APIS = {
    n for n in _public_methods(InfluxDBClient) if n.endswith("_api")
} - READ_CLIENT_APIS
# Bucket methods that change something: everything but the find_* ones.
FORBIDDEN_BUCKET_METHODS = {
    n for n in _public_methods(BucketsApi) if not n.startswith("find_")
}
# Write-side classes and settings of the client.
FORBIDDEN_CLIENT_NAMES = {
    "WriteApi",
    "WriteApiAsync",
    "DeleteApi",
    "DeleteApiAsync",
    "WriteOptions",
    "SYNCHRONOUS",
    "ASYNCHRONOUS",
    "Point",
    "WritePrecision",
}
FORBIDDEN_NAMES = FORBIDDEN_CLIENT_APIS | FORBIDDEN_BUCKET_METHODS | FORBIDDEN_CLIENT_NAMES

# influxdb_client modules the package may import (add one only if it only reads).
ALLOWED_INFLUX_IMPORTS = {"influxdb_client", "influxdb_client.rest"}
# HTTP clients, and Home Assistant services that send requests or run commands.
FORBIDDEN_IMPORTS = (
    "aiohttp",
    "requests",
    "httpx",
    "urllib.request",
    "http.client",
    "homeassistant.helpers.aiohttp_client",
    "homeassistant.helpers.httpx_client",
)
FORBIDDEN_STRINGS = {"rest_command", "shell_command"}

# Flux that writes: to(), wideTo(), sql.to(), http.post() ...
FLUX_WRITE = re.compile(
    r"\|>\s*(?:[A-Za-z_]+\.)?(?:to|wideTo)\s*\(|\b(?:http\.post|sql\.to)\s*\("
)
# Requests from the cards, dashboards and tools, and any direct OpenEMS or
# hems_agent endpoint (the integration reaches both only through InfluxDB).
TEXT_RULES = {
    "fetch()": re.compile(r"\bfetch\s*\("),
    "XMLHttpRequest": re.compile(r"XMLHttpRequest"),
    "hass.callApi()": re.compile(r"\bcallApi\s*\("),
    "sendBeacon()": re.compile(r"\bsendBeacon\s*\("),
    "rest_command/shell_command": re.compile(r"\b(?:rest_command|shell_command)\b"),
    "HTTP method that writes": re.compile(
        r"\bmethod\s*[:=]\s*['\"]?(?:POST|PUT|PATCH|DELETE)\b", re.IGNORECASE
    ),
    "curl/wget sending data": re.compile(
        r"\b(?:curl|wget)\b[^\n]*\s(?:-X\s*(?:POST|PUT|PATCH|DELETE)|--request\s+\S+"
        r"|-d\b|--data\S*|-F\b|--form\b|-T\b|--upload-file\b|--post-\S+)"
    ),
    "OpenEMS JSON-RPC/REST": re.compile(r"jsonrpc|/rest/channel|:8084\b", re.IGNORECASE),
    "OpenEMS or hems_agent host": re.compile(r"\b(?:openems|hems_agent|hems):\d+"),
}


def python_violations(source: str) -> list[str]:
    """What in this Python source writes, or could reach OpenEMS/hems_agent."""

    found: list[str] = []
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            names = [node.attr]
            if (
                isinstance(node.value, ast.Name)
                and node.value.id == "urllib3"
                and node.attr != "exceptions"
            ):
                found.append(f"urllib3.{node.attr} (only urllib3.exceptions)")
        elif isinstance(node, ast.Name):
            names = [node.id]
        elif isinstance(node, ast.alias):
            names = [node.name.rsplit(".", 1)[-1], node.asname or ""]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # getattr(client, "write_api"), services.async_call("rest_command", ...)
            names = [node.value]
        else:
            names = []
        found += [f"{n}" for n in names if n in FORBIDDEN_NAMES | FORBIDDEN_STRINGS]

        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules = [node.module]
        else:
            modules = []
        for module in modules:
            if module.split(".")[0] == "influxdb_client" and module not in ALLOWED_INFLUX_IMPORTS:
                found.append(f"import {module}")
            if any(module == m or module.startswith(m + ".") for m in FORBIDDEN_IMPORTS):
                found.append(f"import {module}")

    found += [f"Flux write {m.group(0)!r}" for m in FLUX_WRITE.finditer(source)]
    found += [
        f"{rule}: {m.group(0)!r}"
        for rule, pattern in TEXT_RULES.items()
        if rule.startswith(("OpenEMS", "rest_command"))
        for m in pattern.finditer(source)
    ]
    return found


def text_violations(text: str) -> list[str]:
    """What in a card, dashboard or tool sends a request that changes something."""

    return [
        f"{rule}: {m.group(0)!r}"
        for rule, pattern in TEXT_RULES.items()
        for m in pattern.finditer(text)
    ]


@pytest.mark.parametrize("path", PYTHON_FILES, ids=lambda p: p.name)
def test_python_code_only_reads(path: Path) -> None:
    assert python_violations(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", OTHER_FILES, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_cards_dashboards_and_tools_send_nothing(path: Path) -> None:
    assert text_violations(path.read_text(encoding="utf-8")) == []


def test_the_scan_covers_the_package() -> None:
    assert PACKAGE / "api.py" in PYTHON_FILES
    assert any(p.suffix == ".js" for p in OTHER_FILES)
    assert any(p.suffix == ".sh" for p in OTHER_FILES)
    # The client's lists are not empty, and hold what matters most.
    assert {
        "write_api",
        "delete_api",
        "authorizations_api",
        "tasks_api",
        "users_api",
        "organizations_api",
    } <= FORBIDDEN_CLIENT_APIS
    assert {"create_bucket", "delete_bucket", "update_bucket"} <= FORBIDDEN_BUCKET_METHODS
    assert "find_buckets" not in FORBIDDEN_BUCKET_METHODS


@pytest.mark.parametrize(
    "source",
    [
        "client.write_api().write(bucket='db', record='m v=1')",
        "from influxdb_client.client.write_api import SYNCHRONOUS",
        "from influxdb_client import Point",
        "client.delete_api().delete(start, stop, '', bucket='db')",
        "client.buckets_api().create_bucket(bucket_name='x')",
        "client.buckets_api().delete_bucket(bucket)",
        "client.authorizations_api().find_authorizations()",
        "client.tasks_api().find_tasks()",
        "getattr(client, 'write_api')",
        "import aiohttp",
        "from homeassistant.helpers.aiohttp_client import async_get_clientsession",
        "urllib3.PoolManager().request('POST', url)",
        "flux = 'from(bucket: \"db\") |> range(start: -1m) |> to(bucket: \"db\")'",
        "flux = '|> experimental.to(bucket: \"agents\")'",
        "await hass.services.async_call('rest_command', 'openems', {})",
        "URL = 'http://openems:8084/jsonrpc'",
    ],
)
def test_the_python_scan_catches_writes(source: str) -> None:
    assert python_violations(source), source


@pytest.mark.parametrize(
    "source",
    [
        "self._query_api = self._client.query_api()",
        "await asyncio.to_thread(self._client.buckets_api().find_buckets)",
        "import influxdb_client\nfrom influxdb_client.rest import ApiException",
        "try:\n    pass\nexcept (urllib3.exceptions.HTTPError, OSError):\n    pass",
        "flux = 'from(bucket: \"db\") |> range(start: -1m) |> toFloat() |> top(n: 1)'",
    ],
)
def test_the_python_scan_lets_reads_through(source: str) -> None:
    assert python_violations(source) == []


@pytest.mark.parametrize(
    "text",
    [
        "await fetch('http://openems:8084/jsonrpc', {method: 'POST'})",
        "hass.callApi('POST', 'services/rest_command/x')",
        "rest_command:\n  set_mode:\n    url: http://hems_agent:8000/mode\n    method: put",
        'curl -X POST "http://openems:8084/rest/channel/x" -d \'{"value": 1}\'',
        'curl -fsSL --data-binary @- "$url"',
    ],
)
def test_the_text_scan_catches_requests(text: str) -> None:
    assert text_violations(text), text


def test_the_text_scan_lets_downloads_through() -> None:
    assert text_violations('curl -fsSL "$url" -o "$out"') == []
