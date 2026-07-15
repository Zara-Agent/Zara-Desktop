"""gen_docs.py — write a repo's docs/ from what the code actually says.

Every fact here is read out of the source with the ast (via code_graph): the
imports, the classes, the functions and their signatures, what calls what. It
is never guessed from a filename, so it can't drift into a confident lie. Where
a file explains itself, that explanation is its own docstring, quoted as-is.

Output, in the repo being documented:

    DOCS.md          — the map: what this repo is, its folders, its hubs
    docs/<path>.md   — one page per source file

Usage:
    python3 gen_docs.py <repo-path> [--title "Name"] [--what "one-line what-it-is"]
"""
from __future__ import annotations

import argparse
import ast
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

CODE_EXT = {".py"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist",
             "build", ".next", ".worktrees", ".pytest_cache"}


# ── helpers ──────────────────────────────────────────────────────────────────
def tracked_files(repo: Path) -> list[Path]:
    """Files git knows about — so generated junk and vendored deps stay out."""
    try:
        out = subprocess.run(["git", "-C", str(repo), "ls-files"],
                             capture_output=True, text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            files = [repo / p for p in out.stdout.splitlines()]
            return [f for f in files if f.is_file()
                    and not any(part in SKIP_DIRS for part in f.parts)]
    except Exception:  # noqa: BLE001
        pass
    return [p for p in repo.rglob("*")
            if p.is_file() and not any(part in SKIP_DIRS for part in p.parts)]


def first_sentence(text: str, limit: int = 200) -> str:
    t = " ".join((text or "").split())
    if not t:
        return ""
    for stop in (". ", " — ", "; "):
        if stop in t[:limit]:
            return t[:t.index(stop) + 1].strip()
    return (t[:limit] + "…") if len(t) > limit else t


def sig(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    try:
        args = ast.unparse(fn.args)
    except Exception:  # noqa: BLE001
        args = "…"
    a = "async " if isinstance(fn, ast.AsyncFunctionDef) else ""
    return f"{a}{fn.name}({args})"


# ── one file ─────────────────────────────────────────────────────────────────
def describe_py(path: Path, rel: str) -> dict:
    src = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return {"rel": rel, "error": f"could not parse: {e}", "lines": src.count("\n") + 1}

    info = {"rel": rel, "lines": src.count("\n") + 1,
            "doc": ast.get_docstring(tree) or "",
            "imports": [], "classes": [], "functions": [], "constants": []}

    for n in tree.body:
        if isinstance(n, ast.Import):
            info["imports"] += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            info["imports"].append(n.module or ".")
        elif isinstance(n, ast.ClassDef):
            methods = [{"sig": sig(m), "doc": first_sentence(ast.get_docstring(m) or "")}
                       for m in n.body
                       if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
            bases = []
            for b in n.bases:
                try:
                    bases.append(ast.unparse(b))
                except Exception:  # noqa: BLE001
                    pass
            info["classes"].append({"name": n.name, "bases": bases,
                                    "doc": ast.get_docstring(n) or "",
                                    "methods": methods})
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            info["functions"].append({"sig": sig(n),
                                      "doc": ast.get_docstring(n) or ""})
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id.isupper():
                    info["constants"].append(t.id)
    return info


def render_py(info: dict, repo_name: str) -> str:
    rel = info["rel"]
    out = [f"# `{rel}`", ""]
    if info.get("error"):
        out += [f"> Could not read this file: {info['error']}", ""]
        return "\n".join(out)

    out.append(f"*{info['lines']} lines · part of {repo_name}*")
    out.append("")

    if info["doc"]:
        out += ["## What this file is for", "",
                "This is what the file says about itself:", "", "```text",
                info["doc"].strip(), "```", ""]
    else:
        out += ["## What this file is for", "",
                "_The file has no description written in it, so the parts below "
                "are read straight from the code._", ""]

    if info["imports"]:
        uniq = sorted(set(i for i in info["imports"] if i))
        out += ["## What it uses", "",
                "Other code this file pulls in:", "",
                ", ".join(f"`{i}`" for i in uniq[:30])
                + (" …" if len(uniq) > 30 else ""), ""]

    if info["constants"]:
        out += ["## Settings it defines", "",
                ", ".join(f"`{c}`" for c in info["constants"]), ""]

    if info["classes"]:
        out += ["## Things (classes) it defines", ""]
        for c in info["classes"]:
            base = f" — built on `{', '.join(c['bases'])}`" if c["bases"] else ""
            out.append(f"### `{c['name']}`{base}")
            out.append("")
            if c["doc"]:
                out += [first_sentence(c["doc"], 300), ""]
            if c["methods"]:
                out += ["What it can do:", ""]
                for m in c["methods"]:
                    line = f"- `{m['sig']}`"
                    if m["doc"]:
                        line += f" — {m['doc']}"
                    out.append(line)
                out.append("")

    if info["functions"]:
        out += ["## Jobs (functions) it defines", ""]
        for f in info["functions"]:
            line = f"- `{f['sig']}`"
            if f["doc"]:
                line += f" — {first_sentence(f['doc'], 220)}"
            out.append(line)
        out.append("")

    if not (info["classes"] or info["functions"]):
        out += ["_This file defines no classes or functions — it is a script or "
                "just settings._", ""]
    return "\n".join(out)


def render_plain(path: Path, rel: str, repo_name: str) -> str:
    try:
        n = path.read_text(encoding="utf-8", errors="replace").count("\n") + 1
    except Exception:  # noqa: BLE001
        n = 0
    kind = {".md": "notes/documentation", ".json": "settings or data",
            ".sh": "a shell script you can run", ".txt": "plain text",
            ".yml": "settings", ".yaml": "settings", ".toml": "settings",
            ".html": "a web page", ".css": "styling for a web page",
            ".js": "browser/Node code", ".ts": "TypeScript code",
            ".tsx": "a TypeScript React screen",
            ".jsx": "a React screen"}.get(path.suffix, "a supporting file")
    return "\n".join([f"# `{rel}`", "", f"*{n} lines · part of {repo_name}*", "",
                      "## What this file is for", "",
                      f"This is {kind}. It holds no Python classes or functions, "
                      f"so there is nothing to map out here — open it directly if "
                      f"you need the contents.", ""])


# ── repo ─────────────────────────────────────────────────────────────────────
def build(repo: Path, title: str, what: str) -> None:
    files = sorted(tracked_files(repo))
    docs_dir = repo / "docs"
    docs_dir.mkdir(exist_ok=True)

    by_folder: dict[str, list[dict]] = {}
    written = 0
    for f in files:
        rel = str(f.relative_to(repo))
        if rel.startswith("docs/") or rel == "DOCS.md":
            continue
        folder = str(Path(rel).parent)
        if f.suffix in CODE_EXT:
            info = describe_py(f, rel)
            page = render_py(info, title)
            summary = first_sentence(info.get("doc", "")) or "(no description in the file)"
        else:
            info = {"rel": rel}
            page = render_plain(f, rel, title)
            summary = ""
        out = docs_dir / (rel.replace(os.sep, "__") + ".md")
        out.write_text(page, encoding="utf-8")
        by_folder.setdefault(folder, []).append(
            {"rel": rel, "summary": summary, "page": out.name})
        written += 1

    # god nodes = the hubs everything leans on; worth naming up front
    hubs = []
    try:
        os.environ["ZARA_REPO_ROOT"] = str(repo)
        import importlib

        import code_graph as cg
        importlib.reload(cg)
        g = cg.build_graph() if hasattr(cg, "build_graph") else cg.cached_graph()
        hubs = (g.get("god_nodes") or [])[:10]
    except Exception:  # noqa: BLE001
        hubs = []

    idx = [f"# {title}", "", what, "",
           "## How to read these docs", "",
           "- This page is the map: what lives where, and which files matter most.",
           "- Every file has its own page under `docs/`. Open the one you care about.",
           "- Those pages are built straight from the code, so they can't go stale "
           "in silence — re-run `gen_docs.py` after a change and they update.", ""]
    if hubs:
        idx += ["## The important bits", "",
                "These are the busiest parts of the code — the pieces most other "
                "files depend on. If you're new here, start with these:", ""]
        idx += [f"- `{h}`" for h in hubs]
        idx += [""]
    idx += [f"## Every folder ({written} files)", ""]
    for folder in sorted(by_folder):
        name = "(top level)" if folder == "." else f"`{folder}/`"
        idx += [f"### {name}", ""]
        for e in sorted(by_folder[folder], key=lambda x: x["rel"]):
            line = f"- [`{e['rel']}`](docs/{e['page']})"
            if e["summary"]:
                line += f" — {e['summary']}"
            idx.append(line)
        idx.append("")
    (repo / "DOCS.md").write_text("\n".join(idx), encoding="utf-8")
    print(f"{title}: wrote DOCS.md + {written} pages in {docs_dir}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--title", default="")
    ap.add_argument("--what", default="")
    a = ap.parse_args()
    repo = Path(a.repo).expanduser().resolve()
    build(repo, a.title or repo.name, a.what or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
