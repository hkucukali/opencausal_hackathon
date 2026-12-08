"""
app/opencausal_helpers.py
=========================

Author: Hüseyin Küçükali
ORCID:  0000-0003-1669-3107

Small helper functions for the public Open Causal API (https://opencausal.org/api/),
written for hackathon use. Standard library only (Python 3.8+), no installs needed.

Endpoints used
--------------
GET https://opencausal.org/api/graphs/        -> {"graph_ids": ["bwoy9fng", ...]}
GET https://opencausal.org/graph/<id>/json/   -> CausalJSON document with the
                                                 top-level keys "graph", "nodes", "edges"

Functions
---------
get_graph_ids()            every graph id on Open Causal, oldest first
get_graph_json(graph_id)   the full CausalJSON document for one graph
get_graph_context(graph)   title, description, research question, statistical unit,
                           population, language
list_node_labels(graph)    node labels only
list_nodes(graph)          label, description, role, "caused_by" and "causes" for each node

Every function that takes `graph` accepts either a graph id (str) or a document you
already fetched with get_graph_json(), so you can download once and reuse it.

Quick start
-----------
>>> from app.opencausal_helpers import *
>>> ids = get_graph_ids()
>>> g = get_graph_json(ids[0])
>>> get_graph_context(g)["title"]
>>> list_node_labels(g)
>>> list_nodes(g)[0]

"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from functools import lru_cache
from typing import Any, Dict, List, Optional, Union

BASE_URL = "https://opencausal.org"
TIMEOUT = 30  # seconds
USER_AGENT = "opencausal-hackathon-helpers/1.0"

# Graph-level metadata fields returned by get_graph_context(), as named in CausalJSON 0.2.
CONTEXT_FIELDS = (
    "title",
    "description",
    "research_question",
    "statistical_unit",
    "population",
    "language",
)

# Notation for each CausalJSON edge type, used for edges that are not plain "causes".
EDGE_MARKS = {
    "directed": "->",              # A is a direct cause of B
    "bidirected": "<->",           # unmeasured common cause of A and B (not mutual causation)
    "undirected": "--",            # adjacent, direction not determined
    "partially_directed": "o->",   # B does not cause A
    "nondirected": "o-o",          # adjacent, both ends undetermined
    "partially_undirected": "o-",  # A does not cause B
}

GraphLike = Union[str, Dict[str, Any]]


class OpenCausalError(RuntimeError):
    """Raised when the API returns an error or a response that can't be read."""


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def _get_text(path: str) -> str:
    url = BASE_URL + path
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise OpenCausalError(
                f"Not found: {url} (unknown id, or a draft that isn't published yet)"
            ) from e
        raise OpenCausalError(f"HTTP {e.code} from {url}") from e
    except urllib.error.URLError as e:
        raise OpenCausalError(f"Could not reach {url}: {e.reason}") from e


@lru_cache(maxsize=512)
def _get_graph_text(graph_id: str) -> str:
    # Cached so calling several helpers on the same id downloads it only once.
    return _get_text(f"/graph/{graph_id}/json/")


def clear_cache() -> None:
    """Forget downloaded graphs (use if a graph was edited during your session)."""
    _get_graph_text.cache_clear()


def _resolve(graph: GraphLike) -> Dict[str, Any]:
    """Accept a graph id or an already-fetched CausalJSON dict."""
    if isinstance(graph, dict):
        return graph
    if isinstance(graph, str):
        return get_graph_json(graph)
    raise TypeError("graph must be a graph id (str) or a CausalJSON dict")


def _clean(value: Any) -> Any:
    """Tidy text fields: normalise line endings, strip spaces, empty -> None."""
    if isinstance(value, str):
        value = value.replace("\r\n", "\n").strip()
        return value or None
    return value


def _label(node: Dict[str, Any]) -> str:
    return _clean(node.get("label")) or node.get("id", "")


# --------------------------------------------------------------------------- #
# 1. All graph ids
# --------------------------------------------------------------------------- #
def get_graph_ids() -> List[str]:
    """
    Return the id of every graph on Open Causal, oldest first.

    Note: the list can include drafts. Drafts can't be exported yet, so
    get_graph_json() raises OpenCausalError (404) for them.
    """
    try:
        data = json.loads(_get_text("/api/graphs/"))
    except json.JSONDecodeError as e:
        raise OpenCausalError("The graph list was not valid JSON") from e
    return list(data.get("graph_ids", []))


# --------------------------------------------------------------------------- #
# 2. Full JSON for one graph
# --------------------------------------------------------------------------- #
def get_graph_json(graph_id: str) -> Dict[str, Any]:
    """
    Return the CausalJSON document for one graph.

    Keys: "graph" (metadata), "nodes" (id, label, role, ...), "edges" (source, target, type, ...).
    Each call returns a fresh dict, so it is safe to modify.
    """
    text = _get_graph_text(graph_id.strip())
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise OpenCausalError(f"Graph {graph_id} did not return valid JSON") from e


# --------------------------------------------------------------------------- #
# 3. Graph context
# --------------------------------------------------------------------------- #
def get_graph_context(graph: GraphLike) -> Dict[str, Optional[str]]:
    """
    Return the graph's context as a dict with the keys:
    title, description, research_question, statistical_unit, population, language.

    Fields the author left empty come back as None.
    """
    meta = _resolve(graph).get("graph", {}) or {}
    return {field: _clean(meta.get(field)) for field in CONTEXT_FIELDS}


# --------------------------------------------------------------------------- #
# 4. Node labels only
# --------------------------------------------------------------------------- #
def list_node_labels(graph: GraphLike) -> List[str]:
    """Return the label of every node, in the order stored in the graph."""
    return [_label(n) for n in _resolve(graph).get("nodes", [])]


# --------------------------------------------------------------------------- #
# 5. Nodes with description and edges
# --------------------------------------------------------------------------- #
def list_nodes(graph: GraphLike) -> List[Dict[str, Any]]:
    """
    Return one dict per node:

        {
          "id":                  "Smoking",
          "label":               "Smoking",
          "description":         "Current smoking status" or None,
          "role":                "exposure" | "outcome" | "covariate",
          "unmeasured":          False,
          "caused_by":           ["Age", "Sex"],         # incoming directed edges (X -> this node)
          "causes":              ["Lung cancer"],        # outgoing directed edges (this node -> Y)
          "other_relationships": ["Smoking <-> Stress"], # non-directed edges, written out in full
        }

    Only "directed" edges mean "causes". Other edge types are listed in
    "other_relationships" so they aren't mistaken for causation; for example a
    bidirected edge (<->) means the two nodes share an unmeasured cause.
    """
    doc = _resolve(graph)
    nodes = doc.get("nodes", [])

    label_of = {n["id"]: _label(n) for n in nodes}
    info: Dict[str, Dict[str, Any]] = {
        n["id"]: {
            "id": n["id"],
            "label": label_of[n["id"]],
            "description": _clean(n.get("description")),
            "role": n.get("role", "covariate"),  # CausalJSON default
            "unmeasured": bool(n.get("unmeasured", False)),
            "caused_by": [],
            "causes": [],
            "other_relationships": [],
        }
        for n in nodes
    }

    for e in doc.get("edges", []):
        src, tgt = e.get("source"), e.get("target")
        if src not in info or tgt not in info:
            continue  # skip edges that point to unknown nodes
        edge_type = e.get("type", "directed")
        if edge_type == "directed":
            info[src]["causes"].append(label_of[tgt])
            info[tgt]["caused_by"].append(label_of[src])
        else:
            mark = EDGE_MARKS.get(edge_type, f"[{edge_type}]")
            text = f"{label_of[src]} {mark} {label_of[tgt]}"
            info[src]["other_relationships"].append(text)
            info[tgt]["other_relationships"].append(text)

    return list(info.values())
