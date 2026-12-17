// The /setup form's helpers: branch names match the server's, and links stay on the site.
import assert from "node:assert/strict";
import { test } from "node:test";
import { branchName, changedFields, guessSystem, safeNext } from "../src/lib/setup.ts";

test("branch names follow the pattern the same way the server does", () => {
  const title = "Add NO_COLOR support (CLI)";
  assert.equal(branchName("firstpr/{number}-{title}", 7, title, "x"), "firstpr/7-add-no-color-support-cli");
  assert.equal(branchName("firstpr/{number}-{title}", 7, "!!!", "x"), "firstpr/7");
  assert.equal(branchName("{login}/{number}", 7, title, "Muskan"), "muskan/7");
  assert.equal(branchName("fix/{title}-{number}", 7, "!!!", "x"), "fix/7");
});

test("the system is guessed from the browser, and unsure means no guess", () => {
  assert.equal(guessSystem("Mozilla/5.0 (Windows NT 10.0; Win64; x64)"), "windows");
  assert.equal(guessSystem("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)"), "macos");
  assert.equal(guessSystem("Mozilla/5.0 (X11; Linux x86_64)"), "linux");
  assert.equal(guessSystem("Mozilla/5.0 (Linux; Android 14)"), "");
  assert.equal(guessSystem("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"), "");
});

test("the way back after saving never leaves the site", () => {
  assert.equal(safeNext("/issues/pallets/flask/1"), "/issues/pallets/flask/1");
  assert.equal(safeNext("//evil.example"), null);
  assert.equal(safeNext("https://evil.example"), null);
  assert.equal(safeNext("/\\evil.example"), null);
  assert.equal(safeNext(null), null);
});

test("a save names the fields it changed", () => {
  const before = {
    commit_name: "A",
    commit_email: "a@b.co",
    system: "linux",
    clone_method: "https",
    projects_folder: "~/p",
    editor: "vim",
    start_default: "ask",
    branch_pattern: "firstpr/{number}",
  };
  assert.deepEqual(changedFields(before, { ...before, system: "macos", editor: "vscode" }), ["System", "Editor"]);
  assert.equal(changedFields(null, before).length, 8);
});
