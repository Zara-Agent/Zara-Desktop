# `memory_graph.py`

*190 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
memory_graph.py — build an Obsidian-style graph of Zara's memory.

Scans her markdown memory (bootstrap/*.md + dated daily notes) and turns it into
a node/edge graph:

  nodes : one per FILE (a hub) + one per ``##`` SECTION inside it
  edges : file→section (hierarchy), ``[[wikilinks]]``, and cross-references
          (a node whose text names another node's title links to it)

Returned as plain dicts so web_server can JSON it straight to the graph tab:

    {"nodes": [{id,label,kind,group,size}], "edges": [{source,target,kind}],
     "groups": ["projects", "user", …]}

Pure stdlib, best-effort: missing dirs are skipped, never raises.
```

## What it uses

Other code this file pulls in:

`__future__`, `os`, `pathlib`, `re`

## Settings it defines

`_WIKILINK`, `_SECTION`, `_H1`, `_DATE`, `_STOP`

## Jobs (functions) it defines

- `_candidate_dirs()`
- `_collect_md()` — All memory .md files, de-duplicated by name (skip archive/ noise).
- `_kind(path: Path)`
- `build_graph(max_section_chars: int=4000)`
- `get_note(node_id: str)` — Return the markdown text behind a graph node id.
