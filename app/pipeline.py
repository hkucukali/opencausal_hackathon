"""Map each node in the configured Open Causal graph to ranked ontology codes."""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any, Callable, Optional

from tqdm import tqdm

from .config import GRAPH_ID, K, ONTOLOGIES
from .matching import find_matches
from .opencausal_helpers import get_graph_context, get_graph_json, list_nodes
from .prompts import QUERY_PROMPT, RERANK_PROMPT
from .utils_llm import ask_llm

TOP_N = 5
SEARCH_ATTEMPTS = 3  # the OLS server sometimes stalls or times out on a single request


def error_text(error: BaseException) -> str:
    """Readable message, unwrapping the exception groups that anyio/MCP raise."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}".rstrip(": ")


async def search_with_retry(query: str, k: int) -> dict:
    for attempt in range(1, SEARCH_ATTEMPTS + 1):
        try:
            return await find_matches(term=query, ontology=ONTOLOGIES, top_k=k)
        except Exception as error:
            if attempt == SEARCH_ATTEMPTS:
                raise
            print(f"\nOLS search failed ({error_text(error)}), retrying {attempt}/{SEARCH_ATTEMPTS - 1}",
                  file=sys.stderr, flush=True)


async def match_nodes(
    graph_id: str = GRAPH_ID,
    k: int = K,
    use_llm: bool = True,
    progress: Optional[Callable[[int, int], None]] = None,
    errors: Optional[dict[str, str]] = None,
) -> dict[str, list[dict[str, Any]]]:
    """Return {node_id: [candidate item, ...]} with up to five OLS items per node, best first.

    Each item has "ontologyId", "curie", "label" and "definition" (see matching.find_matches).
    With use_llm=False the node label is the search query and OLS's own order is kept,
    which needs no WiLLMa key. progress(done, total) is called before the first node and after each one.
    If an errors dict is given, a node whose OLS search keeps failing gets an empty list and
    errors[node_id] = message, and the other nodes still run; without it the failure is raised.
    """
    if not graph_id.strip():
        raise ValueError("Set GRAPH_ID in app/config.py")
    if k < 1:
        raise ValueError("k must be positive")

    graph = get_graph_json(graph_id)
    context = json.dumps(get_graph_context(graph), ensure_ascii=False)
    nodes = list_nodes(graph)
    matches = {}
    if progress:
        progress(0, len(nodes))

    for done, node in enumerate(tqdm(nodes, desc="Graph nodes", unit="node"), start=1):
        node_json = json.dumps(node, ensure_ascii=False)
        if use_llm:
            query = ask_llm(QUERY_PROMPT.format(graph_context=context, node=node_json))["query"]
            if not isinstance(query, str) or not query.strip():
                raise ValueError(f"LLM returned no search query for node {node['id']}")
        else:
            query = node["label"]

        try:
            candidates = await search_with_retry(query, k)
        except Exception as error:
            if errors is None:
                raise
            errors[node["id"]] = error_text(error)
            matches[node["id"]] = []
            if progress:
                progress(done, len(nodes))
            continue
        items = [candidate["item"] for candidate in candidates["items"]]
        by_code = {item["curie"]: item for item in items}
        if len(by_code) != len(items):
            raise ValueError(f"Duplicate candidate codes for node {node['id']}")

        limit = min(TOP_N, len(items))
        if not use_llm or not items:
            codes = list(by_code)[:limit]
        else:
            codes = ask_llm(
                RERANK_PROMPT.format(
                    graph_context=context,
                    node=node_json,
                    candidates=json.dumps(candidates, ensure_ascii=False),
                    limit=limit,
                )
            )["codes"]
            if (
                not isinstance(codes, list)
                or len(codes) != limit
                or len(codes) != len(set(codes))
                or any(code not in by_code for code in codes)
            ):
                raise ValueError(f"LLM returned invalid ranked codes for node {node['id']}")
        matches[node["id"]] = [by_code[code] for code in codes]
        if progress:
            progress(done, len(nodes))

    return matches


async def run_pipeline(graph_id: str = GRAPH_ID, k: int = K, use_llm: bool = True) -> dict[str, list[str]]:
    """Return {node_id: [up to five concept codes, best first]}."""
    matches = await match_nodes(graph_id, k, use_llm)
    return {node_id: [item["curie"] for item in items] for node_id, items in matches.items()}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_pipeline()), ensure_ascii=False, indent=2))
