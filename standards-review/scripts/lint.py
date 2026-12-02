#!/usr/bin/env python3
"""Run every deterministic standards check on the lines a change touched.

Chains gofumpt, gostd (the AST rules), casey_lint's comment rules, and a
type-aware golangci-lint pass, then keeps only findings on changed lines.

With no --base, the diff is against the merge-base with origin/master.

Usage:
  lint.py
  lint.py --base origin/release-v3.31
  lint.py --repo /path/to/worktree --json
  lint.py --all-lines pkg/foo/bar.go
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
SKILL = os.path.dirname(HERE)
GOSTD_SRC = os.path.join(SKILL, "gostd")
GOLANGCI_CONFIG = os.path.join(SKILL, "golangci.yml")
COMMENT_LINT = os.path.join(os.path.dirname(SKILL), "casey-voice", "scripts", "casey_lint.py")
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "standards-review")

# casey_lint's 6.8 is the regex twin of gostd's go.half-split, so gostd wins.
COMMENT_RULES = ("6.1", "6.4", "6.7", "4.11")
SKIP_DIRS = ("vendor/", "third_party/")
# v2.12.2's bundled x/tools loses generic methods from export data, so their callers fail typecheck; v2.14.0 is verified.
GOLANGCI_VERSION = "v2.14.0"
HASH_COMMENT_SUFFIXES = (".yml", ".yaml", ".sh", ".bash", ".py", ".mk")

# Edits here are lost on regeneration or re-sync; the message says where the source lives.
GENERATED_PATHS = [
    ("/hack/test/kind/infra/operator/", "a transient copy of the operator, re-synced by the kind build; edit operator/ instead"),
    ("_versioned_docs/", "versioned docs are snapshots; edit the current calico/, calico-enterprise/, or calico-cloud/ tree"),
]
CHART_CRD = re.compile(r"^charts/.*/crds/.*\.ya?ml$")
BRACE_GROUP = re.compile(r"^\s*-\s+[^#]*\|\|\s*\{")

# Repos that relax a rule, keyed by a substring of their origin URL.
REPO_EXEMPTIONS = {}

# Local additions to the two tables above, such as private repos, kept out of this shared file.
OVERLAY = os.path.expanduser("~/.claude/overlays/standards-review/lint.json")


def load_overlay(path=OVERLAY):
    """Extend GENERATED_PATHS and REPO_EXEMPTIONS from the local overlay file, when it exists."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        extra = json.load(f)
    GENERATED_PATHS.extend(tuple(entry) for entry in extra.get("generated_paths", []))
    for marker, rules in extra.get("repo_exemptions", {}).items():
        REPO_EXEMPTIONS.setdefault(marker, set()).update(rules)

# Errors must be fixed. Warnings get fixed unless the reviewer can say why the rule doesn't fit. Suggestions get weighed.
ERROR_RULES = {
    "errcheck",
    "errorlint",
    "gofumpt",
    "go.type-assert",
    "go.errorf-wrap",
    "go.error-compare",
    "go.logrus-witherror",
    "go.anon-struct",
    "go.anon-interface",
    "go.doc-missing",
    "go.half-split",
    "go.line-length",
    "comment.6.1",
    "comment.6.4",
    "comment.6.7",
    "code.home-path",
    "copyright",
    "comment.cel-empty-string",
    "go.ginkgo-suite-hook",
    "path.generated",
    "path.deleted-chart-crd",
    "path.semaphore-brace",
}
SUGGESTION_RULES = set()
SEVERITY_ORDER = {"error": 0, "warning": 1, "suggestion": 2}


def severity(rule):
    if rule in ERROR_RULES:
        return "error"
    if rule in SUGGESTION_RULES:
        return "suggestion"
    return "warning"


def run(cmd, cwd=None, timeout=600, toolchain=None):
    env = dict(os.environ, GOTOOLCHAIN=toolchain) if toolchain else None
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)


def git(repo, *args):
    out = run(["git", "-C", repo, *args])
    if out.returncode != 0:
        raise SystemExit(f"git {' '.join(args)}: {out.stderr.strip()}")
    return out.stdout


def default_base(repo):
    for ref in ("origin/master", "origin/main", "master", "main"):
        if run(["git", "-C", repo, "rev-parse", "--verify", "--quiet", ref]).returncode == 0:
            return ref
    raise SystemExit("no origin/master or origin/main; pass --base")


def is_go(path):
    return path.endswith(".go")


def has_hash_comments(path):
    """Files whose # comments get the length rule: YAML, shell, Python, Makefiles, Dockerfiles."""
    name = os.path.basename(path)
    return name.endswith(HASH_COMMENT_SUFFIXES) or name in ("Makefile", "Dockerfile") or name.startswith("Dockerfile.")


def changed_files(repo, base, keep):
    """Map each changed file keep() accepts to True if the change added it."""
    files = {}
    for line in git(repo, "diff", "--name-status", "-M", base).splitlines():
        parts = line.split("\t")
        status, path = parts[0], parts[-1]
        if status.startswith("D") or not keep(path):
            continue
        files[path] = status.startswith("A")
    for path in git(repo, "ls-files", "--others", "--exclude-standard").splitlines():
        if keep(path):
            files[path] = True
    return {p: new for p, new in files.items() if not p.startswith(SKIP_DIRS) and "/vendor/" not in p}


def deleted_files(repo, base):
    return [line.split("\t")[-1] for line in git(repo, "diff", "--name-status", "--no-renames", base).splitlines()
            if line.startswith("D")]


def run_path_guards(repo, touched, deleted, lines):
    """Rules about which files a change may touch at all."""
    results = []
    for path in sorted(touched):
        for marker, message in GENERATED_PATHS:
            if marker in "/" + path:
                results.append(finding(path, 1, "path.generated", message, "lint.py", file_level=True))
        if path.startswith(".semaphore/") and path.endswith((".yml", ".yaml")):
            with open(os.path.join(repo, path), encoding="utf-8", errors="replace") as f:
                for n, text in enumerate(f, start=1):
                    if BRACE_GROUP.search(text) and (lines.get(path) is None or n in lines[path]):
                        results.append(finding(path, n, "path.semaphore-brace",
                                               "YAML reads a list item containing { as a map; use a subshell, (echo \"msg\" >&2; exit 1)",
                                               "lint.py"))
    for path in deleted:
        if CHART_CRD.match(path):
            results.append(finding(path, 1, "path.deleted-chart-crd",
                                   "removing a CRD from a shipped chart makes helm uninstall it, and every resource of its kind, on upgrade; keep it",
                                   "lint.py", file_level=True))
    return results


def changed_lines(repo, base, files):
    """Map each file to the set of its lines the change added, or None for every line."""
    lines = {p: None if new else set() for p, new in files.items()}
    tracked = [p for p, new in files.items() if not new]
    if not tracked:
        return lines
    diff = git(repo, "diff", "-U0", "--no-color", "-M", base, "--", *tracked)
    current = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
            continue
        m = re.match(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", line)
        if m and current in lines and lines[current] is not None:
            start = int(m.group(1))
            count = 1 if m.group(2) is None else int(m.group(2))
            lines[current].update(range(start, start + count))
    return lines


def version_tuple(v):
    parts = [int(x) for x in re.findall(r"\d+", v)[:3]]
    return tuple(parts + [0] * (3 - len(parts)))


def go_directive(go_mod):
    try:
        with open(go_mod, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^go\s+(\d+\.\d+(?:\.\d+)?)\s*$", line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def needed_toolchain(repo, files):
    """The toolchain the repo's go.mod asks for, or None when the local Go is new enough."""
    wants = [go_directive(os.path.join(root, "go.mod")) for root in {module_root(repo, p) for p in files} if root]
    wants = [w for w in wants if w]
    if not wants:
        return None
    need = max(wants, key=version_tuple)
    local = run(["go", "env", "GOVERSION"], cwd=GOSTD_SRC, toolchain="local").stdout.strip()
    if version_tuple(need) <= version_tuple(local):
        return None
    return "go" + ".".join(str(n) for n in version_tuple(need))


def gostd_binary(toolchain, notes):
    binary = os.path.join(CACHE, f"gostd-{toolchain}" if toolchain else "gostd")
    sources = [os.path.join(GOSTD_SRC, f) for f in os.listdir(GOSTD_SRC) if f.endswith((".go", ".mod"))]
    newest = max(os.path.getmtime(s) for s in sources)
    if not os.path.exists(binary) or os.path.getmtime(binary) < newest:
        os.makedirs(CACHE, exist_ok=True)
        out = run(["go", "-C", GOSTD_SRC, "build", "-o", binary, "."], toolchain=toolchain)
        if out.returncode != 0:
            if toolchain:
                notes.append(f"could not build gostd with {toolchain}, so newer syntax won't parse: {out.stderr.strip()[:200]}")
                return gostd_binary(None, notes)
            raise SystemExit(f"building gostd: {out.stderr.strip()}")
    return binary


def golangci_binary(toolchain, notes):
    """The pinned golangci-lint, built with a Go at least as new as the repo's, since older builds refuse to load it."""
    gobin = os.path.join(CACHE, f"golangci-{GOLANGCI_VERSION}-{toolchain or 'local'}")
    binary = os.path.join(gobin, "golangci-lint")
    if not os.path.exists(binary):
        out = subprocess.run(
            ["go", "install", f"github.com/golangci/golangci-lint/v2/cmd/golangci-lint@{GOLANGCI_VERSION}"],
            cwd=GOSTD_SRC, capture_output=True, text=True, timeout=1200,
            env=dict(os.environ, GOTOOLCHAIN=toolchain or "local", GOBIN=gobin))
        if out.returncode != 0:
            notes.append(f"could not build golangci-lint {GOLANGCI_VERSION}, using the installed one: {out.stderr.strip()[:200]}")
            return shutil.which("golangci-lint")
    return binary


def finding(path, line, rule, message, source, file_level=False):
    return {
        "file": path,
        "line": line,
        "rule": rule,
        "message": message,
        "source": source,
        "file_level": file_level,
    }


def run_gostd(repo, files, year, toolchain, notes):
    new = ",".join(p for p, is_new in files.items() if is_new)
    cmd = [gostd_binary(toolchain, notes), "-json", f"-year={year}"]
    if new:
        cmd.append(f"-new={new}")
    out = run(cmd + sorted(files), cwd=repo)
    if out.returncode == 2:
        raise SystemExit(f"gostd: {out.stderr.strip()}")
    return [finding(f["file"], f["line"], f["rule"], f["message"], "gostd", f.get("file_level", False))
            for f in json.loads(out.stdout or "[]")]


def run_gofumpt(repo, files, notes):
    if not shutil.which("gofumpt"):
        notes.append("gofumpt not installed; formatting unchecked")
        return []
    results = []
    for path in sorted(files):
        out = run(["gofumpt", "-d", path], cwd=repo)
        for hunk in re.finditer(r"^@@ -(\d+)(?:,(\d+))? \+\S+ @@\n((?:[ +-].*\n?)*)", out.stdout, re.M):
            start = int(hunk.group(1))
            count = 1 if hunk.group(2) is None else int(hunk.group(2))
            first_change = next((i for i, l in enumerate(hunk.group(3).splitlines()) if l[:1] in "+-"), 0)
            results.append(finding(path, start + first_change, "gofumpt",
                                   f"not gofumpt-clean (run gofumpt -w {path})", "gofumpt"))
            results[-1]["span"] = (start, start + max(count, 1) - 1)
    return results


def run_comments(repo, files, notes, rules=COMMENT_RULES):
    if not os.path.exists(COMMENT_LINT):
        notes.append(f"casey_lint not found at {COMMENT_LINT}; comment rules unchecked")
        return []
    results = []
    for path in sorted(files):
        out = run([sys.executable, COMMENT_LINT, "--type", "comment", "--json", path], cwd=repo)
        for f in json.loads(out.stdout or "[]"):
            if f["rule"] in rules:
                results.append(finding(path, f["line"], f"comment.{f['rule']}", f"{f['fix']}: {f['text']}", "casey_lint"))
    return results


def module_root(repo, path):
    d = os.path.dirname(os.path.join(repo, path))
    while d.startswith(repo):
        if os.path.exists(os.path.join(d, "go.mod")):
            return d
        d = os.path.dirname(d)
    return None


def run_golangci(repo, files, toolchain, notes):
    binary = golangci_binary(toolchain, notes)
    if not binary:
        notes.append("golangci-lint not installed; errcheck and errorlint skipped")
        return []
    by_module = {}
    for path in files:
        root = module_root(repo, path)
        if root:
            pkg = "./" + os.path.relpath(os.path.dirname(os.path.join(repo, path)), root)
            by_module.setdefault(root, set()).add(pkg)
    results = []
    for root, pkgs in sorted(by_module.items()):
        cmd = [binary, "run", "-c", GOLANGCI_CONFIG, "--output.json.path=stdout",
               "--output.text.path=", "--show-stats=false", *sorted(pkgs)]
        try:
            out = run(cmd, cwd=root, timeout=600, toolchain=toolchain)
        except subprocess.TimeoutExpired:
            notes.append(f"golangci-lint timed out in {root}; errcheck and errorlint skipped")
            continue
        try:
            issues = json.loads(out.stdout.strip().splitlines()[0]).get("Issues") or []
        except (json.JSONDecodeError, IndexError, AttributeError):
            reason = (out.stderr.strip().splitlines() or ["no output"])[-1][:200]
            notes.append(f"golangci-lint could not load packages in {os.path.relpath(root, repo) or '.'}: {reason}")
            continue
        broken = sorted({os.path.relpath(os.path.join(root, i["Pos"]["Filename"]), repo)
                         for i in issues if i["FromLinter"] == "typecheck"})
        if broken:
            notes.append(f"golangci-lint hit type errors in {', '.join(broken)}; errcheck and errorlint may be partial there, so do checklist D4 by hand")
        for issue in issues:
            if issue["FromLinter"] == "typecheck":
                continue
            path = os.path.relpath(os.path.join(root, issue["Pos"]["Filename"]), repo)
            results.append(finding(path, issue["Pos"]["Line"], issue["FromLinter"], issue["Text"], "golangci-lint"))
    return results


def in_scope(f, lines):
    touched = lines.get(f["file"], set())
    if touched is None or f.get("file_level"):
        return True
    if "span" in f:
        lo, hi = f["span"]
        return any(n in touched for n in range(lo, hi + 1))
    return f["line"] in touched


def report(results, notes, base):
    for note in notes:
        print(f"note: {note}")
    for f in sorted(results, key=lambda f: (SEVERITY_ORDER[f["severity"]], f["file"], f["line"])):
        print(f"{f['file']}:{f['line']}: [{f['severity'].upper()}] {f['rule']}: {f['message']}")
    counts = {level: sum(1 for f in results if f["severity"] == level) for level in SEVERITY_ORDER}
    print(f"\n{counts['error']} errors, {counts['warning']} warnings, {counts['suggestion']} suggestions on changed lines (base {base})")
    print("Lint only. The checklist and convention pass run in the caseydavenport:standards-reviewer agent.")


def main():
    load_overlay()
    p = argparse.ArgumentParser(description="diff-scoped standards lint")
    p.add_argument("files", nargs="*", help="limit to these files (repo-relative)")
    p.add_argument("--repo", default=".", help="repo or worktree to lint")
    p.add_argument("--base", help="ref to diff against; its merge-base with HEAD is used")
    p.add_argument("--all-lines", action="store_true", help="lint every line of the given files")
    p.add_argument("--no-golangci", action="store_true", help="skip the slow type-aware pass")
    p.add_argument("--json", action="store_true")
    p.add_argument("--strict", action="store_true", help="exit non-zero on warnings too")
    args = p.parse_args()

    repo = git(os.path.expanduser(args.repo), "rev-parse", "--show-toplevel").strip()
    base_ref = args.base or default_base(repo)
    base = git(repo, "merge-base", base_ref, "HEAD").strip()

    if args.all_lines:
        if not args.files:
            p.error("--all-lines needs files")
        touched = {f: False for f in args.files}
        files = {f: False for f in args.files if is_go(f)}
        scripts = {f: False for f in args.files if has_hash_comments(f)}
        deleted = []
        lines = {f: None for f in args.files}
    else:
        touched = changed_files(repo, base, lambda path: True)
        deleted = deleted_files(repo, base)
        if args.files:
            wanted = set(args.files)
            touched = {f: new for f, new in touched.items() if f in wanted}
            deleted = [f for f in deleted if f in wanted]
        files = {f: new for f, new in touched.items() if is_go(f)}
        scripts = {f: new for f, new in touched.items() if has_hash_comments(f)}
        lines = changed_lines(repo, base, touched)

    notes = []
    results = run_path_guards(repo, touched, deleted, lines)
    results += run_comments(repo, scripts, notes, rules=("6.1", "4.11"))
    if files:
        toolchain = needed_toolchain(repo, files)
        results += run_gofumpt(repo, files, notes)
        results += run_gostd(repo, files, time.localtime().tm_year, toolchain, notes)
        results += run_comments(repo, files, notes)
        if not args.no_golangci:
            results += run_golangci(repo, files, toolchain, notes)
    for f in [f for f in results if f["rule"] == "go.parse"]:
        notes.append(f"gostd could not parse {f['file']}, AST rules skipped: {f['message']}")
    origin = run(["git", "-C", repo, "remote", "get-url", "origin"]).stdout.strip()
    exempt = set()
    for marker, rules in REPO_EXEMPTIONS.items():
        if marker in origin:
            exempt |= rules
            notes.append(f"{marker} relaxes {', '.join(sorted(rules))}")
    results = [f for f in results if f["rule"] != "go.parse" and f["rule"] not in exempt and in_scope(f, lines)]
    for f in results:
        f.pop("span", None)
        f["severity"] = severity(f["rule"])

    label = f"{base_ref}@{base[:10]}"
    if args.json:
        json.dump({"base": label, "files": sorted({**files, **scripts}), "notes": notes, "findings": results}, sys.stdout, indent=1)
        print()
    else:
        report(results, notes, label)
    blocking = [f for f in results if f["severity"] == "error" or (args.strict and f["severity"] == "warning")]
    sys.exit(1 if blocking else 0)


if __name__ == "__main__":
    main()
