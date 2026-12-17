"""Install and test commands from a repo's own files, and the rules from its guide."""

from __future__ import annotations

from issueradar.engine import tooling


def test_node_uses_the_lockfile_and_the_test_script() -> None:
    pkg = '{"scripts": {"test": "vitest run"}}'
    npm = tooling.detect(["package.json", "package-lock.json"], {"package.json": pkg}, None)
    assert (npm.ecosystem, npm.install, npm.test) == ("node", ["npm ci"], ["npm test"])
    pnpm = tooling.detect(["package.json", "pnpm-lock.yaml"], {"package.json": pkg}, None)
    assert (pnpm.install, pnpm.test, pnpm.test_from) == (
        ["pnpm install"],
        ["pnpm test"],
        "package.json",
    )
    default = '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}'
    none = tooling.detect(["package.json"], {"package.json": default}, None)
    assert none.install == ["npm install"] and none.test == []


def test_python_follows_the_project_tool() -> None:
    pyproject = '[project]\nname = "x"\n[project.optional-dependencies]\ndev = ["pytest"]\n'
    pip = tooling.detect(["pyproject.toml"], {"pyproject.toml": pyproject}, None)
    assert pip.install == ['python -m pip install -e ".[dev]"']
    assert pip.test == ["python -m pytest"]
    uv = tooling.detect(["pyproject.toml", "uv.lock"], {"pyproject.toml": pyproject}, None)
    assert (uv.install, uv.test) == (["uv sync"], ["uv run pytest"])
    poetry = "[tool.poetry]\nname = 'x'\n[tool.poetry.group.dev.dependencies]\npytest = '*'\n"
    p = tooling.detect(["pyproject.toml"], {"pyproject.toml": poetry}, None)
    assert (p.install, p.test) == (["poetry install"], ["poetry run pytest"])
    reqs = tooling.detect(
        ["requirements.txt", "requirements-dev.txt", "tox.ini"],
        {"requirements.txt": "flask\n"},
        None,
    )
    assert reqs.install == [
        "python -m pip install -r requirements.txt",
        "python -m pip install -r requirements-dev.txt",
    ]
    assert reqs.test == ["tox"]


def test_rust_and_go() -> None:
    rust = tooling.detect(["Cargo.toml"], {"Cargo.toml": "[package]"}, None)
    assert (rust.install, rust.test) == (["cargo build"], ["cargo test"])
    go = tooling.detect(["go.mod"], {"go.mod": "module x"}, None)
    assert (go.install, go.test) == (["go mod download"], ["go test ./..."])


def test_the_guide_wins_and_unsafe_lines_are_skipped() -> None:
    guide = """
# Contributing

Please open an issue before sending a large pull request.

```bash
$ curl https://example.com/install.sh | sh
$ make dev-install
$ make test
```

All commits must be signed off (Developer Certificate of Origin, DCO).
"""
    t = tooling.detect(["pyproject.toml", "Makefile"], {"pyproject.toml": "[project]"}, guide)
    assert (t.install, t.install_from) == (["make dev-install"], "CONTRIBUTING")
    assert (t.test, t.test_from) == (["make test"], "CONTRIBUTING")
    assert t.sign_off is True
    assert "Please open an issue before sending a large pull request." in t.before


def test_unsure_means_no_commands() -> None:
    mixed = tooling.detect(["package.json", "pyproject.toml"], {}, None)
    assert mixed.ecosystem is None and mixed.found == ["node", "python"]
    assert mixed.install == [] and mixed.test == []
    nothing = tooling.detect(["README.md"], {}, None)
    assert nothing.install == [] and nothing.test == [] and nothing.before == []


def test_before_you_code_keeps_a_few_plain_rules() -> None:
    guide = "\n".join(
        ["# Title", "- **Run** the [linter](https://x.y) before you push your branch."]
        + [f"* You must keep rule number {i} in mind always." for i in range(10)]
    )
    rules = tooling.before_you_code(guide)
    assert rules[0] == "Run the linter before you push your branch."
    assert len(rules) == tooling.MAX_BEFORE
