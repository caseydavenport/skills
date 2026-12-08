#!/usr/bin/env python3
"""Decides whether a PR has architectural implications worth an architecture pass.

Review mode runs the architecture-reviewer agent only when this prints "run": true.
It compares each touched package's exported surface at the merge base and the head,
so a receiver rename or a new comment doesn't count. Go is parsed in full; TypeScript
and Python only report new exported types. Prints JSON: run, reasons, packages, stats.
"""

import argparse
import json
import os
import re
import subprocess
import sys

CODE_EXTS = (".go", ".py", ".ts", ".tsx", ".js", ".jsx")

# Paths that never carry architecture: tests, fixtures, docs, CI and dependency pins.
SKIP_PATTERNS = [
    r"_test\.go$", r"(^|/)test_[^/]*\.py$", r"_test\.py$", r"\.(test|spec)\.[jt]sx?$",
    r"(^|/)(testdata|fv|e2e|tests?|mocks?|fakes?|vendor|node_modules|docs?)/",
    r"(^|/)\.(github|semaphore|argoci)/",
    r"\.pb(\.gw)?\.go$", r"zz_generated", r"_gen(erated)?\.go$", r"(^|/)generated/",
]


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=check).stdout


def show(repo, rev, path):
    """Returns a file's text at rev, or "" when it doesn't exist there."""
    r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def is_code(path, text):
    """Reports whether a changed path is source an architect would judge."""
    if not path.endswith(CODE_EXTS):
        return False
    if any(re.search(p, path) for p in SKIP_PATTERNS):
        return False

    # Go marks generated files in their header, whatever their path.
    head = "\n".join(text.splitlines()[:5])
    return not ("Code generated" in head and "DO NOT EDIT" in head)


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def go_signature(text, start):
    """Returns a func declaration's signature: the text from start up to the
    brace that opens its body, with whitespace collapsed. An empty interface
    or struct in the signature would end it early, so they are renamed first."""
    depth, out = 0, []
    for ch in text[start:]:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch in "{\n" and depth == 0:
            break
        out.append(ch)
    return " ".join("".join(out).split())


def go_block(text, start):
    """Returns the body of a struct or interface starting at the brace at
    start, as its exported member lines sorted, with struct tags dropped."""
    depth, end = 0, start
    for end in range(start, len(text)):
        if text[end] == "{":
            depth += 1
        elif text[end] == "}":
            depth -= 1
            if depth == 0:
                break
    members = []
    for line in text[start + 1:end].splitlines():
        line = re.sub(r"`[^`]*`", "", line).strip()
        if re.match(r"[A-Z]", line):
            members.append(" ".join(line.split()))
    return sorted(members)


def go_surface(text):
    """Maps each top-level declaration in a Go file to its signature. Keys are
    "func Name", "func (*Recv) Name" or "type Name"; type values include their
    kind and exported members. Unexported names are kept only for interfaces."""
    text = strip_comments(text).replace("interface{}", "any").replace("struct{}", "struct_")
    surface = {}

    # Functions and methods. The receiver keeps its type and drops its variable
    # name, so renaming it isn't a change. Other packages can't reach a method
    # on an unexported type, so it's skipped.
    for m in re.finditer(r"^func (\((?:\w+ )?(\*?\w+)(?:\[[^\]]*\])?\) )?(\w+)", text, re.M):
        recv, name = m.group(2), m.group(3)
        if not name[0].isupper() or (recv and not recv.lstrip("*")[0].isupper()):
            continue
        sig = go_signature(text, m.end())
        surface[f"func ({recv}) {name}" if recv else f"func {name}"] = sig

    # Types, including the ones inside a grouped "type ( ... )" block. A
    # tab-indented match counts only inside such a block, since elsewhere it
    # is a struct field or a local type.
    groups = [(g.start(), text.find("\n)", g.start())) for g in re.finditer(r"^type \($", text, re.M)]
    for m in re.finditer(r"^(type |\t)(\w+)(?:\[[^\]]*\])? (struct|interface)\s*\{", text, re.M):
        if m.group(1) == "\t" and not any(s < m.start() < e for s, e in groups):
            continue
        name, kind = m.group(2), m.group(3)
        if not (name[0].isupper() or kind == "interface"):
            continue
        surface[f"type {name}"] = f"{kind} " + "; ".join(go_block(text, m.end() - 1))
    for m in re.finditer(r"^type ([A-Z]\w*)(?:\[[^\]]*\])? (=?\s*[^\s{(][^\n]*)$", text, re.M):
        surface.setdefault(f"type {m.group(1)}", " ".join(m.group(2).split()))
    return surface


def go_import_path(repo, head, pkg_dir):
    """Returns a package directory's Go import path, from the nearest go.mod
    above it at head, or None when there is no go.mod."""
    d = pkg_dir
    while True:
        mod = show(repo, head, os.path.join(d, "go.mod"))
        if mod:
            m = re.search(r"^module\s+(\S+)", mod, re.M)
            if not m:
                return None
            rel = os.path.relpath(pkg_dir, d) if d else pkg_dir
            return m.group(1) if rel in (".", "") else f"{m.group(1)}/{rel}"
        if not d:
            return None
        d = os.path.dirname(d)


def imported_elsewhere(repo, head, pkg_dir):
    """Reports whether any Go file outside pkg_dir imports it at head."""
    path = go_import_path(repo, head, pkg_dir)
    if not path:
        return False
    out = git(repo, "grep", "-l", "-F", f'"{path}"', head, "--", "*.go", check=False)
    for line in out.splitlines():
        f = line.split(":", 1)[1]
        if os.path.dirname(f) != pkg_dir:
            return True
    return False


# New exported types in the languages the gate doesn't parse in full.
OTHER_TYPE_RES = {
    ".ts": r"^export (?:default )?(?:abstract )?(?:class|interface|type|enum) (\w+)",
    ".tsx": r"^export (?:default )?(?:abstract )?(?:class|interface|type|enum) (\w+)",
    ".py": r"^class ([A-Za-z]\w*)",
}


def gate(repo, base, head, min_packages, min_lines):
    """Returns the gate's verdict for the merge base of base and head."""
    mb = git(repo, "merge-base", base, head).strip()
    changed = git(repo, "diff", "--numstat", "--no-renames", mb, head).splitlines()

    # Sort the changed files into source the gate judges, by package directory.
    code, lines = {}, 0
    for row in changed:
        added, removed, path = row.split("\t")
        text = show(repo, head, path) or show(repo, mb, path)
        if not is_code(path, text):
            continue
        code.setdefault(os.path.dirname(path), []).append(path)
        if added != "-":
            lines += int(added) + int(removed)

    reasons = []
    for pkg, files in sorted(code.items()):
        ext = os.path.splitext(files[0])[1]
        base_files = [f for f in git(repo, "ls-tree", "--name-only", mb, f"{pkg}/" if pkg else ".").splitlines()]

        # A directory with source at head and none at the base is a new module.
        if not any(f.endswith(CODE_EXTS) and is_code(f, "") for f in base_files):
            reasons.append(f"new package {pkg or '.'}")
            continue

        if ext == ".go":
            reasons += go_reasons(repo, mb, head, pkg, [f for f in files if f.endswith(".go")])
        elif ext in OTHER_TYPE_RES:
            for f in files:
                before = set(re.findall(OTHER_TYPE_RES[ext], show(repo, mb, f), re.M))
                after = set(re.findall(OTHER_TYPE_RES[ext], show(repo, head, f), re.M))
                reasons += [f"new exported type {n} in {f}" for n in sorted(after - before)]

    # A change spread over many packages can move logic across package lines
    # even when no exported name changes.
    if len(code) >= min_packages and lines >= min_lines:
        reasons.append(f"{lines} changed source lines across {len(code)} packages")

    return {
        "run": bool(reasons),
        "reasons": reasons,
        "packages": sorted(code),
        "stats": {"merge_base": mb, "source_files": sum(len(v) for v in code.values()), "source_lines": lines},
    }


def go_reasons(repo, mb, head, pkg, files):
    """Lists why a Go package's change is architectural: a new interface, a new
    exported type, or any change to the exported surface of a package that
    other packages import."""
    before, after = {}, {}
    for f in files:
        before.update(go_surface(show(repo, mb, f)))
        after.update(go_surface(show(repo, head, f)))

    reasons = []
    for key in sorted(after.keys() - before.keys()):
        if key.startswith("type ") and after[key].startswith("interface"):
            reasons.append(f"new interface {key[5:]} in {pkg}")
        elif key.startswith("type "):
            reasons.append(f"new exported type {key[5:]} in {pkg}")

    # Added, removed or changed exported names matter once callers outside the
    # package depend on them.
    touched = [k for k in after.keys() - before.keys() if not k.startswith("type ")]
    touched += list(before.keys() - after.keys())
    touched += [k for k in before.keys() & after.keys() if before[k] != after[k]]
    if touched and imported_elsewhere(repo, head, pkg):
        reasons.append(f"exported surface of shared package {pkg} changed: " + ", ".join(sorted(touched)[:5]))
    return reasons


def self_test():
    """Checks go_surface on the cases that tripped earlier versions."""
    a = "package x\nfunc (document *W) SetID(id string) { document.ID = id }\n"
    b = "package x\n// SetID sets it.\nfunc (w *W) SetID(id string) {\n\tw.ID = id\n}\n"
    assert go_surface(a) == go_surface(b), "receiver rename must not change the surface"

    c = "package x\nfunc New(\n\ta int,\n\tb interface{},\n) interface{} {\n\treturn nil\n}\n"
    assert go_surface(c) == {"func New": "( a int, b any, ) any"}, go_surface(c)

    d = "package x\ntype S struct {\n\tA int `json:\"a\"`\n\tb int\n}\ntype i interface {\n\tDo()\n}\n"
    assert go_surface(d) == {"type S": "struct A int", "type i": "interface Do()"}, go_surface(d)

    e = "package x\ntype (\n\tR interface {\n\t\tRun() error\n\t}\n)\n"
    assert go_surface(e) == {"type R": "interface Run() error"}, go_surface(e)

    f = "package x\ntype T struct {\n\tSpec struct {\n\t\tN int\n\t}\n}\n"
    assert list(go_surface(f)) == ["type T"], "a nested struct field is not a type"
    print("arch_gate self-test ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", help="worktree at the PR head")
    ap.add_argument("--base", help="base ref; the gate diffs from its merge base with head")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--min-packages", type=int, default=3, help="package spread that triggers on its own")
    ap.add_argument("--min-lines", type=int, default=150, help="changed source lines the spread also needs")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        self_test()
        return
    if not (args.repo and args.base):
        ap.error("--repo and --base are required")
    json.dump(gate(args.repo, args.base, args.head, args.min_packages, args.min_lines), sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
