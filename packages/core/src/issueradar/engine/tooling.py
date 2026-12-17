"""How to install a repo and run its tests, from its own files; and its rules to read first.

Pure: it gets the names of the files at the repo's root, the text of its manifest
files (package.json, pyproject.toml, requirements.txt, Cargo.toml, go.mod) and its
CONTRIBUTING guide, and gives commands that work in bash and PowerShell alike.

What CONTRIBUTING says wins over what the manifests suggest. When the files do not
make it clear (no manifest, or several kinds and no word from CONTRIBUTING), the
commands stay empty and the page says "check CONTRIBUTING" instead of guessing.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import asdict, dataclass, field
from typing import Any

from issueradar.engine.health import detect_flags

MAX_BEFORE = 6
MAX_LINE = 200

# Commands a CONTRIBUTING guide may give: the tool must come first on the line.
_TOOL = re.compile(
    r"^(?:python3? -m pip|pip3?|uv|poetry|pdm|hatch|tox|nox|pytest|python3? -m pytest|"
    r"npm|pnpm|yarn|bun|npx|cargo|go|make|just|mvn|\./mvnw|gradle|\./gradlew|bundle|rake)\b"
)
_TEST = re.compile(r"\b(test|tests|pytest|tox|nox|check)\b")
_INSTALL = re.compile(r"\b(install|sync|ci|bootstrap|develop|download|setup|build)\b")
# Never offered for copying, even when a guide has them.
_UNSAFE = re.compile(r"\bsudo\b|\brm\b|\||[;`]|\$\(|>|<|curl|wget")
_FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
_INLINE = re.compile(r"`([^`\n]+)`")
# Sentences in a guide that say what to do before or while coding.
_RULE = re.compile(
    r"\b(must|please|before|make sure|ensure|required?|always|don't|do not|sign|"
    r"changelog|pre-commit|lint|format|test|commit message|squash|rebase|discuss)\b",
    re.IGNORECASE,
)


@dataclass
class Tooling:
    # node, python, rust or go; None when unknown or mixed.
    ecosystem: str | None = None
    found: list[str] = field(default_factory=list)  # every kind seen at the root
    install: list[str] = field(default_factory=list)
    install_from: str | None = None  # the file the install commands came from
    test: list[str] = field(default_factory=list)
    test_from: str | None = None
    # Short rules from CONTRIBUTING to read before coding.
    before: list[str] = field(default_factory=list)
    # The guide asks for Signed-off-by on every commit (git commit -s).
    sign_off: bool = False
    pre_commit: bool = False
    contributing_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _commands(text: str) -> list[str]:
    out: list[str] = []
    blocks = [line for block in _FENCE.findall(text) for line in block.splitlines()]
    inline = _INLINE.findall(_FENCE.sub("", text))
    for raw in [*blocks, *inline]:
        line = raw.strip().removeprefix("$ ").removeprefix("> ").strip()
        if line and len(line) <= 120 and _TOOL.match(line) and not _UNSAFE.search(line):
            out.append(line)
    return out


def from_contributing(text: str | None) -> tuple[list[str], list[str]]:
    """The first install and the first test command a guide gives, if any."""
    install: list[str] = []
    test: list[str] = []
    for line in _commands(text or ""):
        if _TEST.search(line):
            if not test:
                test = [line]
        elif _INSTALL.search(line) and not install:
            install = [line]
    return install, test


def before_you_code(text: str | None) -> list[str]:
    """A few of the guide's rules, as plain sentences, in the guide's order."""
    if not text:
        return []
    out: list[str] = []
    prose = _FENCE.sub("", text)
    for raw in prose.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "|", "<", "!", "[!")):
            continue
        line = re.sub(r"^([-*+]|\d+[.)])\s+", "", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)  # links: keep the words
        line = re.sub(r"[*_`]", "", line).strip()
        if len(line) < 20 or len(line) > MAX_LINE or not _RULE.search(line):
            continue
        if line not in out:
            out.append(line)
        if len(out) >= MAX_BEFORE:
            break
    return out


def _node(names: set[str], text: str) -> tuple[list[str], list[str]]:
    try:
        data = json.loads(text)
    except ValueError:
        data = {}
    declared = str(data.get("packageManager") or "").split("@")[0]
    if declared == "pnpm" or "pnpm-lock.yaml" in names:
        pm, install = "pnpm", "pnpm install"
    elif declared == "yarn" or "yarn.lock" in names:
        pm, install = "yarn", "yarn install"
    elif declared == "bun" or names & {"bun.lockb", "bun.lock"}:
        pm, install = "bun", "bun install"
    else:
        pm, install = "npm", "npm ci" if "package-lock.json" in names else "npm install"
    script = str((data.get("scripts") or {}).get("test") or "")
    has_test = bool(script) and "no test specified" not in script
    test = [f"{pm} test" if pm != "bun" else "bun run test"] if has_test else []
    return [install], test


def _python(names: set[str], files: dict[str, str]) -> tuple[list[str], list[str]]:
    text = files.get("pyproject.toml")
    data: dict[str, Any] = {}
    if text:
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError:
            data = {}
    tool = data.get("tool") or {}
    everything = " ".join(files.values()).lower()
    pytest = "pytest" in everything or bool(names & {"pytest.ini", "conftest.py"})
    if "uv.lock" in names:
        return ["uv sync"], ["uv run pytest"] if pytest else []
    if "poetry" in tool or "poetry.lock" in names:
        return ["poetry install"], ["poetry run pytest"] if pytest else []
    if "pdm.lock" in names:
        return ["pdm install"], ["pdm run pytest"] if pytest else []
    if text:
        extras = (data.get("project") or {}).get("optional-dependencies") or {}
        groups = data.get("dependency-groups") or {}
        wanted = ("dev", "test", "tests", "testing")
        extra = next((name for name in wanted if name in extras), None)
        group = next((name for name in wanted if name in groups), None)
        if extra:
            install = [f'python -m pip install -e ".[{extra}]"']
        elif group:
            install = [f"python -m pip install -e . --group {group}"]
        else:
            install = ["python -m pip install -e ."]
    else:
        install = ["python -m pip install -r requirements.txt"]
        for extra_file in ("requirements-dev.txt", "requirements-test.txt"):
            if extra_file in names:
                install.append(f"python -m pip install -r {extra_file}")
    if pytest:
        test = ["python -m pytest"]
    elif "tox.ini" in names:
        test = ["tox"]
    elif "noxfile.py" in names:
        test = ["nox"]
    else:
        test = []
    return install, test


KINDS = {
    "node": ("package.json",),
    "python": ("pyproject.toml", "requirements.txt"),
    "rust": ("Cargo.toml",),
    "go": ("go.mod",),
}


def detect(
    names: list[str],
    files: dict[str, str],
    contributing: str | None,
    contributing_url: str | None = None,
) -> Tooling:
    """Install and test commands for a repo, and what its guide asks for."""
    present = set(names) | set(files)
    found = [kind for kind, marks in KINDS.items() if any(m in present for m in marks)]
    flags = detect_flags(contributing, issue_required_rule=False)
    out = Tooling(
        found=found,
        before=before_you_code(contributing),
        sign_off=flags.dco,
        pre_commit=".pre-commit-config.yaml" in present,
        contributing_url=contributing_url,
    )
    guide_install, guide_test = from_contributing(contributing)
    install: list[str] = []
    test: list[str] = []
    source: str | None = None
    if len(found) == 1:
        out.ecosystem = found[0]
        if found[0] == "node":
            install, test = _node(present, files.get("package.json", "{}"))
            source = "package.json"
        elif found[0] == "python":
            install, test = _python(present, files)
            source = "pyproject.toml" if "pyproject.toml" in present else "requirements.txt"
        elif found[0] == "rust":
            install, test, source = ["cargo build"], ["cargo test"], "Cargo.toml"
        else:
            install, test, source = ["go mod download"], ["go test ./..."], "go.mod"
    if guide_install:
        out.install, out.install_from = guide_install, "CONTRIBUTING"
    elif install:
        out.install, out.install_from = install, source
    if guide_test:
        out.test, out.test_from = guide_test, "CONTRIBUTING"
    elif test:
        out.test, out.test_from = test, source
    return out
