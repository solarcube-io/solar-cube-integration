"""Register the installed dashboard cards in Home Assistant's resource store.

Run by install_frontend_deps.sh with the store's path as the argument and the
resource URLs (one per line, ``/local/solar_cube/<card>/<file>.js?v=<version>``)
in RESOURCE_URLS.

There is one entry per card file. A new installer run changes the ``?v=`` of
the existing entry instead of adding another one: with both, the browser loads
the card twice, the second copy fails to register its elements ("has already
been used with this registry") and, after a card update, the old copy may be
the one that wins. Entries left like that by older versions are merged.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import uuid
from typing import Any


def _split_multi_url(value: str) -> list[str]:
    """Split an entry that older versions wrote with several URLs in one."""

    text = value.replace("\\n", "\n")
    return [part.strip() for part in text.splitlines() if part.strip()] or [value]


def _path(url: str) -> str:
    return url.split("?", 1)[0]


def find_items(data: Any) -> list[Any] | None:
    """Return the store's list of resources, or None for an unknown layout."""

    if not isinstance(data, dict):
        return None
    inner = data.get("data")
    if isinstance(inner, dict) and isinstance(inner.get("items"), list):
        return inner["items"]
    if isinstance(inner, list):
        return inner
    if isinstance(data.get("items"), list):
        return data["items"]
    return None


def merge(items: list[Any], urls: list[str]) -> tuple[int, int, int]:
    """Bring ``items`` in line with ``urls``, in place.

    Returns (added, updated, removed). Entries for other paths are not touched.
    """

    int_ids = [it["id"] for it in items if isinstance(it, dict) and isinstance(it.get("id"), int)]
    next_id = max(int_ids, default=0) + 1

    def new_id() -> Any:
        nonlocal next_id
        if not int_ids:
            return uuid.uuid4().hex
        next_id += 1
        return next_id - 1

    # Entries holding several URLs become one entry per URL.
    removed = 0
    expanded: list[Any] = []
    for it in items:
        url = it.get("url") if isinstance(it, dict) else None
        if isinstance(url, str) and ("\n" in url or "\\n" in url):
            removed += 1
            expanded.extend(
                {"id": new_id(), "type": it.get("type", "module"), "url": part}
                for part in _split_multi_url(url)
            )
        else:
            expanded.append(it)

    wanted = {_path(url): url for url in urls}
    added = updated = 0
    seen: set[str] = set()
    result: list[Any] = []
    for it in expanded:
        url = it.get("url") if isinstance(it, dict) else None
        path = _path(url) if isinstance(url, str) else None
        if path is None or path not in wanted:
            result.append(it)
            continue
        if path in seen:
            removed += 1  # a duplicate of a card file kept above
            continue
        seen.add(path)
        if url != wanted[path]:
            it["url"] = wanted[path]
            updated += 1
        result.append(it)

    for path, url in wanted.items():
        if path not in seen:
            result.append({"id": new_id(), "type": "module", "url": url})
            added += 1

    items[:] = result
    return added, updated, removed


def main(storage_path: str) -> None:
    raw_urls = os.environ.get("RESOURCE_URLS", "").replace("\\n", "\n")
    urls = [line.strip() for line in raw_urls.splitlines() if line.strip()]

    with open(storage_path, encoding="utf-8") as handle:
        raw = handle.read()
    data = json.loads(raw) if raw.strip() else {}

    items = find_items(data)
    if items is None:
        raise SystemExit("Unsupported lovelace_resources format; leaving manual steps")

    added, updated, removed = merge(items, urls)
    if not (added or updated or removed):
        print("Resources already up to date")
        return

    with open(f"{storage_path}.bak.{int(time.time())}", "w", encoding="utf-8") as handle:
        handle.write(raw)

    fd, tmp_path = tempfile.mkstemp(
        dir=os.path.dirname(storage_path), prefix=".lovelace_resources.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, storage_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    print(f"Resources: {added} added, {updated} updated, {removed} duplicate(s) removed")


if __name__ == "__main__":
    main(sys.argv[1])
