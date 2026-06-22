"""memory_graph.py — build an Obsidian-style graph of Zara's memory.

Scans her markdown memory (bootstrap/*.md + dated daily notes) and turns it into
a node/edge graph:

  nodes : one per FILE (a hub) + one per ``##`` SECTION inside it
  edges : file→section (hierarchy), ``[[wikilinks]]``, and cross-references
          (a node whose text names another node's title links to it)

Returned as plain dicts so web_server can JSON it straight to the graph tab:

    {"nodes": [{id,label,kind,group,size}], "edges": [{source,target,kind}],
     "groups": ["projects", "user", …]}

Pure stdlib, best-effort: missing dirs are skipped, never raises.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]")
_SECTION = re.compile(r"^##\s+(.*)$", re.MULTILINE)
_H1 = re.compile(r"^#\s+(.*)$", re.MULTILINE)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STOP = {"the", "and", "for", "with", "next", "work", "basics", "status", "goal",
         "stack", "notes", "todo", "done", "key", "active", "completed"}


def _candidate_dirs() -> list[Path]:
    here = Path(__file__).resolve().parent
    repo = here.parent
    cands = [
        os.environ.get("AGENT_MEMORY_DIR"),
        f"{repo}/memory",
        os.path.expanduser("~/.zara-orb/zara_memory"),
        f"{here}/.memory",
    ]
    out, seen = [], set()
    for c in cands:
        if not c:
            continue
        p = Path(os.path.expanduser(c)).resolve()
        if p.is_dir() and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _collect_md() -> list[Path]:
    """All memory .md files, de-duplicated by name (skip archive/ noise)."""
    files: dict[str, Path] = {}
    for d in _candidate_dirs():
        for f in d.rglob("*.md"):
            if "archive" in f.parts:
                continue
            files.setdefault(f.name + ":" + f.parent.name, f)
    return sorted(files.values(), key=lambda p: p.name)


def _kind(path: Path) -> str:
    stem = path.stem
    if _DATE.match(stem):
        return "daily"
    if path.parent.name == "bootstrap":
        return "bootstrap"
    return "note"


def build_graph(max_section_chars: int = 4000) -> dict:
    nodes: list[dict] = []
    edges: list[dict] = []
    by_id: dict[str, dict] = {}
    title_index: dict[str, str] = {}   # lowercased title -> node id
    texts: dict[str, str] = {}         # node id -> its text (for cross-ref scan)
    groups: set[str] = set()

    files = _collect_md()
    for f in files:
        try:
            raw = f.read_text(errors="ignore")
        except Exception:  # noqa: BLE001
            continue
        kind = _kind(f)
        group = f.stem if kind == "bootstrap" else ("daily" if kind == "daily" else f.stem)
        groups.add(group)
        h1 = _H1.search(raw)
        flabel = (h1.group(1).strip() if h1 else f.stem).strip()
        fid = f"file:{f.parent.name}/{f.stem}"
        sections = list(_SECTION.finditer(raw))
        fnode = {"id": fid, "label": flabel or f.stem, "kind": "file",
                 "subkind": kind, "group": group, "size": 8 + min(len(sections), 12)}
        nodes.append(fnode); by_id[fid] = fnode
        title_index[flabel.lower()] = fid
        title_index[f.stem.lower()] = fid
        texts[fid] = raw[:max_section_chars]

        # section nodes
        for i, m in enumerate(sections):
            stitle = m.group(1).strip()
            start = m.end()
            end = sections[i + 1].start() if i + 1 < len(sections) else len(raw)
            body = raw[start:end].strip()
            sid = f"{fid}#sec{i}"
            snode = {"id": sid, "label": stitle, "kind": "section",
                     "subkind": kind, "group": group,
                     "size": 4 + min(body.count("\n") + 1, 8)}
            nodes.append(snode); by_id[sid] = snode
            texts[sid] = body[:max_section_chars]
            if len(stitle) >= 4 and stitle.lower() not in _STOP:
                title_index.setdefault(stitle.lower(), sid)
            edges.append({"source": fid, "target": sid, "kind": "contains"})

    # wikilinks + cross-reference edges
    seen_edge: set[tuple] = {(e["source"], e["target"]) for e in edges}
    titles = [(t, nid) for t, nid in title_index.items() if len(t) >= 4 and t not in _STOP]
    for nid, text in texts.items():
        low = text.lower()
        # explicit [[wikilinks]]
        for w in _WIKILINK.findall(text):
            tgt = title_index.get(w.strip().lower())
            if tgt and tgt != nid and (nid, tgt) not in seen_edge:
                seen_edge.add((nid, tgt)); edges.append({"source": nid, "target": tgt, "kind": "link"})
        # title mentions (cap a few per node so it doesn't become a hairball)
        refs = 0
        for t, tgt in titles:
            if tgt == nid or refs >= 4:
                continue
            if by_id.get(tgt, {}).get("group") == by_id.get(nid, {}).get("group"):
                continue  # same file already linked via hierarchy
            if re.search(r"\b" + re.escape(t) + r"\b", low):
                key = (nid, tgt)
                if key not in seen_edge and (tgt, nid) not in seen_edge:
                    seen_edge.add(key); edges.append({"source": nid, "target": tgt, "kind": "ref"})
                    refs += 1

    return {"nodes": nodes, "edges": edges, "groups": sorted(groups),
            "counts": {"files": sum(1 for n in nodes if n["kind"] == "file"),
                       "sections": sum(1 for n in nodes if n["kind"] == "section"),
                       "edges": len(edges)}}


def get_note(node_id: str) -> dict:
    """Return the markdown text behind a graph node id.

    File node id  : ``file:<parent>/<stem>``        -> the file's intro (before §1)
    Section node id: ``file:<parent>/<stem>#sec<i>`` -> that ``##`` section's body
    """
    if not node_id or not node_id.startswith("file:"):
        return {"label": "", "text": "", "error": "bad id"}
    base, _, sec = node_id.partition("#")
    rel = base[len("file:"):]            # "<parent>/<stem>"
    parent, _, stem = rel.rpartition("/")
    path = None
    for f in _collect_md():
        if f.stem == stem and (not parent or f.parent.name == parent):
            path = f
            break
    if path is None:
        return {"label": stem, "text": "", "error": "not found"}
    raw = path.read_text(errors="ignore")
    if sec.startswith("sec"):
        try:
            i = int(sec[3:])
        except ValueError:
            i = -1
        sections = list(_SECTION.finditer(raw))
        if 0 <= i < len(sections):
            m = sections[i]
            start = m.end()
            end = sections[i + 1].start() if i + 1 < len(sections) else len(raw)
            return {"label": m.group(1).strip(), "text": raw[start:end].strip(),
                    "file": path.stem}
        return {"label": stem, "text": "", "error": "no such section"}
    # file node: the bit before the first "## "
    h1 = _H1.search(raw)
    first = _SECTION.search(raw)
    intro = raw[(h1.end() if h1 else 0):(first.start() if first else len(raw))].strip()
    label = (h1.group(1).strip() if h1 else stem)
    return {"label": label, "text": intro or "(this note is just section headers — click a section)",
            "file": path.stem}


if __name__ == "__main__":
    import json
    g = build_graph()
    print(json.dumps(g["counts"]))
    print("groups:", g["groups"])
