# `code_graph.py`

*328 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
code_graph.py — Zara-native codebase knowledge graph (no third-party deps).

Parses the repo with Python's `ast` into a node/edge graph:

  nodes : modules (files), classes, functions/methods
  edges : contains (module→class/func), import (module→module),
          inherit (class→base), call (func→func, best-effort name match)

Plus "god nodes" (highest-degree symbols) and communities (top-level package).
The output shape matches the memory graph, so the same force-graph UI renders it:

    {"nodes":[{id,label,kind,group,size,god}], "edges":[{source,target,kind}],
     "groups":[...], "counts":{...}, "god_nodes":[...]}

Pure stdlib → runs identically on the desktop and on the phone. Best-effort:
unparseable/huge files degrade to a bare module node; nothing raises.
```

## What it uses

Other code this file pulls in:

`__future__`, `ast`, `os`, `pathlib`

## Settings it defines

`_SKIP_DIRS`, `_MAX_FILE_BYTES`, `_MAX_NODES`

## Jobs (functions) it defines

- `find_repo_root(start: str | None=None)`
- `_py_files(root: Path)`
- `_group_of(rel: str)`
- `_mod_name(rel: str)`
- `build_graph(root: str | None=None)`
- `_best_mod(dotted: str, mod_by_name: dict)`
- `_dedupe(edges, valid_ids)`
- `_score(nodes, edges)`
- `_prune(nodes, edges, cap)`
- `get_node(node_id: str, root: str | None=None)` — Source/docstring behind a code node (for click-to-inspect).
- `cached_graph(refresh: bool=False)`
- `_neighbors(g: dict, nid: str)`
- `register(gw)` — Add code-graph query tools to the gateway so Zara can reason about her own codebase (the 'graphify' capability, native).
