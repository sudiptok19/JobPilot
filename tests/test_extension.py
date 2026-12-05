"""Phase 7: the Chrome extension's safety rules, permissions, and field mapping."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

EXTENSION = Path(__file__).parent.parent / "extension"
PAGE_SCRIPTS = ["content.js", "fieldmap.js"]  # the code that runs inside application pages

ATS_HOSTS = {
    "https://boards.greenhouse.io/*",
    "https://job-boards.greenhouse.io/*",
    "https://jobs.lever.co/*",
    "https://jobs.ashbyhq.com/*",
}

# Ways a script could press a button or submit a form. None may appear in page scripts.
FORBIDDEN = {
    "click() call": r"\.click\s*\(",
    "submit() call": r"\.submit\s*\(",
    "requestSubmit": r"requestSubmit",
    "synthetic mouse/pointer/keyboard/submit event": r"new\s+(Mouse|Pointer|Keyboard|Submit)Event",
    "dispatching click or submit": r"""new\s+Event\s*\(\s*["'](click|submit)["']""",
    "Enter key press": r"""["']Enter["']""",
    "form action/method change": r"\.(action|method)\s*=",
}


def manifest() -> dict:
    return json.loads((EXTENSION / "manifest.json").read_text())


@pytest.mark.parametrize("script", PAGE_SCRIPTS)
def test_page_scripts_never_click_or_submit(script: str) -> None:
    source = (EXTENSION / script).read_text()
    for what, pattern in FORBIDDEN.items():
        assert not re.search(pattern, source), f"{script} must never submit: found {what}"


def test_content_script_states_the_rule() -> None:
    assert "NEVER submits" in (EXTENSION / "content.js").read_text()


def test_manifest_is_limited_to_ats_pages_and_localhost() -> None:
    m = manifest()
    assert m["manifest_version"] == 3
    assert set(m["host_permissions"]) == ATS_HOSTS | {"http://localhost:8000/*"}
    assert m.get("permissions", []) == []  # no tabs, scripting, storage or <all_urls>
    for script in m["content_scripts"]:
        assert set(script["matches"]) <= ATS_HOSTS
        assert script["js"] == ["fieldmap.js", "content.js"]


def test_extension_never_mentions_linkedin_hosts() -> None:
    for path in EXTENSION.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".js", ".html"}:
            assert "linkedin.com" not in path.read_text().lower(), path


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_field_mapping_node_tests() -> None:
    result = subprocess.run(
        ["node", "--test", *map(str, sorted((EXTENSION / "tests").glob("*.test.js")))],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
