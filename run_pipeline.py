"""Map each node in the configured Open Causal graph to ranked ontology codes."""

from __future__ import annotations

import asyncio
import json

from tqdm import tqdm

from config import GRAPH_ID, K, ONTOLOGIES
from matching import find_matches
from opencausal_helpers import get_graph_context, get_graph_json, list_nodes
from prompts import QUERY_PROMPT, RERANK_PROMPT
from utils_llm import ask_llm


async def run_pipeline(graph_id: str = GRAPH_ID, k: int = K) -> dict[str, list[str]]:
    """Return {node_id: [up to five concept codes, best first]}."""
    if not graph_id.strip():
        raise ValueError("Set GRAPH_ID in config.py")
    if k < 1:
        raise ValueError("k must be positive")

    graph = get_graph_json(graph_id)
    context = json.dumps(get_graph_context(graph), ensure_ascii=False)
    ranked = {}

    for node in tqdm(list_nodes(graph), desc="Graph nodes", unit="node"):
        node_json = json.dumps(node, ensure_ascii=False)
        query = ask_llm(QUERY_PROMPT.format(graph_context=context, node=node_json))["query"]
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"LLM returned no search query for node {node['id']}")

        candidates = await find_matches(
            term=query,
            ontology=ONTOLOGIES,
            top_k=k,
        )
        items = candidates["items"]
        codes = [candidate["item"]["curie"] for candidate in items]
        if len(codes) != len(set(codes)):
            raise ValueError(f"Duplicate candidate codes for node {node['id']}")
        if not items:
            ranked[node["id"]] = []
            continue

        answer = ask_llm(
            RERANK_PROMPT.format(
                graph_context=context,
                node=node_json,
                candidates=json.dumps(candidates, ensure_ascii=False),
                limit=min(5, len(items)),
            )
        )["codes"]
        if (
            not isinstance(answer, list)
            or len(answer) != min(5, len(items))
            or len(answer) != len(set(answer))
            or any(code not in codes for code in answer)
        ):
            raise ValueError(f"LLM returned invalid ranked codes for node {node['id']}")
        ranked[node["id"]] = answer

    return ranked


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_pipeline()), ensure_ascii=False, indent=2))
