"""The card list shown after a failed download must match what the installer downloads."""

import json
import re
from pathlib import Path

from custom_components.solar_cube import DEFAULT_DASHBOARD_DEPENDENCIES

PACKAGE = Path(__file__).resolve().parents[1] / "custom_components" / "solar_cube"
INSTALLER = PACKAGE / "tools" / "install_frontend_deps.sh"
DEPENDENCIES_JSON = PACKAGE / "dashboards" / "dependencies.json"


def _installer_repositories() -> list[str]:
    """Repositories the frontend installer downloads, in its order."""
    text = INSTALLER.read_text(encoding="utf-8")
    return re.findall(
        r'install_(?:release|repo_archive) "([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"', text
    )


def test_installer_list_is_found() -> None:
    assert len(_installer_repositories()) >= 10


def test_dependencies_json_matches_installer() -> None:
    deps = json.loads(DEPENDENCIES_JSON.read_text(encoding="utf-8"))
    assert [d["repository"] for d in deps] == _installer_repositories()
    assert all(d.get("name") for d in deps)


def test_default_list_matches_dependencies_json() -> None:
    deps = json.loads(DEPENDENCIES_JSON.read_text(encoding="utf-8"))
    assert deps == DEFAULT_DASHBOARD_DEPENDENCIES
