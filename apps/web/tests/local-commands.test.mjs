// "Work on my computer": commands for each system and each clone method.
import assert from "node:assert/strict";
import { test } from "node:test";
import { buildCommands, elapsed, folderPath } from "../src/lib/local-commands.ts";

const tools = {
  ecosystem: "python",
  found: ["python"],
  install: ['python -m pip install -e ".[dev]"'],
  install_from: "pyproject.toml",
  test: ["python -m pytest"],
  test_from: "pyproject.toml",
  sign_off: false,
  pre_commit: true,
  contributing_url: null,
};

const base = {
  folder: "~/projects",
  upstream: "pallets/flask",
  fork: "muskan/flask",
  branch: "firstpr/7-fix-docs",
  number: 7,
  editor: "vscode",
  name: "Muskan",
  email: "1+muskan@users.noreply.github.com",
  tooling: tools,
};

const block = (blocks, key) => blocks.find((b) => b.key === key);
const code = (input) => block(buildCommands(input), "code").lines;

for (const system of ["windows", "macos", "linux"]) {
  for (const clone of ["https", "ssh", "gh"]) {
    test(`${system} with ${clone}: clone the fork, check out the branch, add upstream`, () => {
      const folder = system === "windows" ? "%USERPROFILE%\\projects" : "~/projects";
      const lines = code({ ...base, system, clone, folder });
      const text = lines.join("\n");
      if (system === "windows") {
        assert.equal(lines[0], 'New-Item -ItemType Directory -Force -Path "$env:USERPROFILE\\projects" | Out-Null');
        assert.equal(lines[1], 'Set-Location "$env:USERPROFILE\\projects"');
        assert.ok(text.includes("git config user.name 'Muskan'"));
      } else {
        assert.deepEqual(lines.slice(0, 2), ['mkdir -p "$HOME/projects"', 'cd "$HOME/projects"']);
        assert.ok(text.includes('git config user.name "Muskan"'));
      }
      if (clone === "https") {
        assert.ok(text.includes("git clone https://github.com/muskan/flask.git"));
        assert.ok(text.includes("git remote add upstream https://github.com/pallets/flask.git"));
      } else if (clone === "ssh") {
        assert.ok(text.includes("git clone git@github.com:muskan/flask.git"));
        assert.ok(text.includes("git remote add upstream git@github.com:pallets/flask.git"));
      } else {
        assert.ok(text.includes("gh repo clone muskan/flask"));
        assert.ok(!text.includes("git remote add"));
      }
      assert.ok(lines.indexOf("cd flask") < lines.indexOf("git checkout firstpr/7-fix-docs"));
      assert.ok(text.includes("git fetch upstream"));
    });
  }

  test(`${system}: install uses a virtual environment in the shell's own syntax`, () => {
    const install = block(buildCommands({ ...base, system, clone: "https" }), "install");
    const activate = system === "windows" ? ".venv\\Scripts\\Activate.ps1" : "source .venv/bin/activate";
    assert.ok(install.lines.includes(activate));
    assert.equal(install.lines.at(-1), "pre-commit install");
    assert.equal(install.note, "From pyproject.toml.");
  });
}

test("unclear repos say check CONTRIBUTING instead of guessing", () => {
  const blocks = buildCommands({ ...base, system: "linux", clone: "https", tooling: null });
  assert.match(block(blocks, "install").lines[0], /Check CONTRIBUTING/);
  assert.match(block(blocks, "test").lines[0], /Check CONTRIBUTING/);
  const mixed = { ...tools, ecosystem: null, found: ["node", "python"], install: [], test: [] };
  const note = block(buildCommands({ ...base, system: "linux", clone: "https", tooling: mixed }), "install").note;
  assert.match(note, /mixes node and python/);
});

test("the commit message template, sign-off and push", () => {
  const plain = block(buildCommands({ ...base, system: "macos", clone: "ssh" }), "push").lines;
  assert.deepEqual(plain, ["git add -A", 'git commit -m "Fix #7: <what you changed>"', "git push"]);
  const signed = { ...tools, sign_off: true };
  const push = block(buildCommands({ ...base, system: "macos", clone: "ssh", tooling: signed }), "push");
  assert.equal(push.lines[1], 'git commit -s -m "Fix #7: <what you changed>"');
});

test("make on Windows gets a word of warning, and editors without a command are left out", () => {
  const make = { ...tools, install: ["make install"], test: ["make test"], install_from: "CONTRIBUTING" };
  const blocks = buildCommands({ ...base, system: "windows", clone: "https", tooling: make, editor: "jetbrains" });
  assert.match(block(blocks, "install").note, /WSL or Git Bash/);
  assert.equal(block(blocks, "editor"), undefined);
  assert.ok(!block(blocks, "install").lines.some((l) => l.includes("venv")));
});

test("names and paths are quoted so the shell cannot run them", () => {
  const lines = code({ ...base, system: "linux", clone: "https", name: 'Ana "$(rm)"' });
  assert.ok(lines.includes('git config user.name "Ana \\"\\$(rm)\\""'));
  const ps = code({ ...base, system: "windows", clone: "https", folder: "C:\\code", name: "O'Brien $x" });
  assert.ok(ps.includes("git config user.name 'O''Brien $x'"));
  assert.equal(folderPath("C:\\my $dir", "windows"), '"C:\\my `$dir"');
  assert.equal(folderPath("/srv/code", "linux"), '"/srv/code"');
});

test("time on this issue reads naturally", () => {
  const start = "2026-12-10T10:00:00Z";
  assert.equal(elapsed(start, "2026-12-10T10:45:00Z"), "45 min");
  assert.equal(elapsed(start, "2026-12-10T13:05:00Z"), "3 h 5 min");
  assert.equal(elapsed(start, "2026-12-12T14:00:00Z"), "2 days 4 h");
  assert.equal(elapsed(start, "2026-12-11T10:00:00Z"), "1 day");
});
