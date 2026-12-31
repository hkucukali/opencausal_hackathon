"""Map each node in the configured Open Causal graph to ranked ontology codes."""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any, Callable, Optional

from tqdm import tqdm

from .config import (
    GRAPH_ID,
    K,
    LLM_BASED_ONTOLOGIES_SEARCH,
    MAX_SELECTED_ONTOLOGIES,
    MODEL,
    ONTOLOGIES,
)
from .matching import find_matches, get_ontology_catalog, ontology_ids
from .opencausal_helpers import get_graph_context, get_graph_json, list_nodes
from .prompts import ONTOLOGY_SELECTION_PROMPT, QUERY_PROMPT, RERANK_PROMPT
from .utils_llm import ask_llm

TOP_N = 5
SEARCH_ATTEMPTS = 3  # the OLS server sometimes stalls or times out on a single request
MAX_NODE_LLM_ERRORS = 3
RESULTS_DIR = Path(__file__).resolve().parent.parent / "data" / "results"


@dataclass
class PipelineMetrics:
    graph_name: str | None = None
    node_count: int = 0
    ontologies: str = ONTOLOGIES
    ontology_source: str = "config"
    graph_loading_seconds: float = 0.0
    ontology_selection_seconds: float = 0.0
    query_generation_seconds: float = 0.0
    ontology_search_seconds: float = 0.0
    reranking_seconds: float = 0.0


def error_text(error: BaseException) -> str:
    """Readable message, unwrapping the exception groups that anyio/MCP raise."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}".rstrip(": ")


class NodeLLMError(RuntimeError):
    """The node exhausted its WiLLMa retries."""


@dataclass
class NodeLLM:
    node_id: str
    failures: int = 0

    def ask(self, prompt: str, step: str, key: str, is_valid: Callable[[Any], bool]) -> Any:
        while True:
            try:
                value = ask_llm(prompt)[key]
                if not is_valid(value):
                    raise ValueError(f"WiLLMa returned invalid {key}")
                return value
            except Exception as error:
                self.failures += 1
                message = (
                    f"WiLLMa {step} failed for node {self.node_id} "
                    f"({self.failures}/{MAX_NODE_LLM_ERRORS}): {error_text(error)}"
                )
                if self.failures >= MAX_NODE_LLM_ERRORS:
                    raise NodeLLMError(message) from error
                print(f"\n{message}. Retrying {step}.", file=sys.stderr, flush=True)


def select_additional_ontologies(
    graph_context: str, nodes: list[dict[str, Any]], required: list[str]
) -> list[str]:
    if type(MAX_SELECTED_ONTOLOGIES) is not int or MAX_SELECTED_ONTOLOGIES < 1:
        raise ValueError("Set MAX_SELECTED_ONTOLOGIES in app/config.py to a positive integer")
    remaining = MAX_SELECTED_ONTOLOGIES - len(required)
    if remaining < 0:
        raise ValueError("MAX_SELECTED_ONTOLOGIES must cover all required IDs in ONTOLOGIES")
    if remaining == 0:
        return []

    catalog = get_ontology_catalog()
    available = {ontology_id: details for ontology_id, details in catalog.items() if ontology_id not in required}
    if not available:
        return []
    minimum = 0 if required else 1
    limit = min(remaining, len(available))
    required_catalog = {ontology_id: catalog.get(ontology_id) for ontology_id in required}
    answer = ask_llm(ONTOLOGY_SELECTION_PROMPT.format(
        graph_context=graph_context,
        nodes=json.dumps(nodes, ensure_ascii=False),
        required=json.dumps(required_catalog, ensure_ascii=False),
        catalog=json.dumps(available, ensure_ascii=False),
        minimum=minimum,
        limit=limit,
    ))
    ids = answer.get("ontology_ids") if isinstance(answer, dict) else None
    if (
        not isinstance(ids, list)
        or not minimum <= len(ids) <= limit
        or any(not isinstance(ontology_id, str) or ontology_id not in available for ontology_id in ids)
        or len(ids) != len(set(ids))
    ):
        raise ValueError(f"WiLLMa must select {minimum} to {limit} distinct additional ontology IDs from the OLS catalog")
    return ids


async def search_with_retry(query: str, k: int, ontologies: str) -> dict:
    for attempt in range(1, SEARCH_ATTEMPTS + 1):
        try:
            return await find_matches(term=query, ontology=ontologies, top_k=k)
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
    *,
    metrics: PipelineMetrics | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Return {node_id: [candidate item, ...]} with up to five OLS items per node, best first.

    Each item has "ontologyId", "curie", "label" and "definition" (see matching.find_matches).
    With use_llm=False the node label is the search query and OLS's own order is kept,
    which needs no WiLLMa key. progress(done, total) is called before the first node and after each one.
    Nodes that exhaust WiLLMa retries get an empty list and an error when errors is given.
    If an errors dict is given, a node whose OLS search keeps failing gets an empty list and
    errors[node_id] = message, and the other nodes still run; without it the failure is raised.
    If metrics is given, record the graph title and node count, and time each step.
    """
    if not graph_id.strip():
        raise ValueError("Set GRAPH_ID in app/config.py")
    if k < 1:
        raise ValueError("k must be positive")

    if metrics is None:
        metrics = PipelineMetrics()
    step_start = perf_counter()
    graph = get_graph_json(graph_id)
    graph_context = get_graph_context(graph)
    context = json.dumps(graph_context, ensure_ascii=False)
    nodes = list_nodes(graph)
    metrics.graph_name = graph_context.get("title")
    metrics.node_count = len(nodes)
    metrics.graph_loading_seconds += perf_counter() - step_start
    matches = {}
    if progress:
        progress(0, len(nodes))

    ontologies = ONTOLOGIES
    metrics.ontology_source = "config"
    if nodes and use_llm and LLM_BASED_ONTOLOGIES_SEARCH:
        step_start = perf_counter()
        required = ontology_ids(ONTOLOGIES)
        additional = select_additional_ontologies(context, nodes, required)
        metrics.ontology_selection_seconds += perf_counter() - step_start
        if additional:
            ontologies = ", ".join(required + additional)
            metrics.ontology_source = "llm"
            print(f"WiLLMa added ontologies: {', '.join(additional)}", file=sys.stderr, flush=True)
    metrics.ontologies = ontologies

    for done, node in enumerate(tqdm(nodes, desc="Graph nodes", unit="node"), start=1):
        node_id = node["id"]
        llm = NodeLLM(node_id)
        try:
            step_start = perf_counter()
            try:
                if use_llm:
                    node_json = json.dumps(node, ensure_ascii=False)
                    query = llm.ask(
                        QUERY_PROMPT.format(graph_context=context, node=node_json),
                        "query generation",
                        "query",
                        lambda value: isinstance(value, str) and bool(value.strip()),
                    )
                else:
                    query = node["label"]
            finally:
                metrics.query_generation_seconds += perf_counter() - step_start

            step_start = perf_counter()
            try:
                candidates = await search_with_retry(query, k, ontologies)
            except Exception as error:
                if errors is None:
                    raise
                errors[node_id] = error_text(error)
                matches[node_id] = []
                continue
            finally:
                metrics.ontology_search_seconds += perf_counter() - step_start

            items = [candidate["item"] for candidate in candidates["items"]]
            by_code = {item["curie"]: item for item in items}
            if len(by_code) != len(items):
                raise ValueError(f"Duplicate candidate codes for node {node_id}")

            limit = min(TOP_N, len(items))
            if not use_llm or not items:
                codes = list(by_code)[:limit]
            else:
                step_start = perf_counter()
                try:
                    codes = llm.ask(
                        RERANK_PROMPT.format(
                            graph_context=context,
                            node=node_json,
                            candidates=json.dumps(candidates, ensure_ascii=False),
                            limit=limit,
                        ),
                        "reranking",
                        "codes",
                        lambda value: (
                            isinstance(value, list)
                            and len(value) == limit
                            and all(isinstance(code, str) and code in by_code for code in value)
                            and len(set(value)) == limit
                        ),
                    )
                finally:
                    metrics.reranking_seconds += perf_counter() - step_start
            matches[node_id] = [by_code[code] for code in codes]
        except NodeLLMError as error:
            if errors is not None:
                errors[node_id] = str(error)
            matches[node_id] = []
            print(f"\n{error}. Skipping node.", file=sys.stderr, flush=True)
        finally:
            if progress and node_id in matches:
                progress(done, len(nodes))

    return matches


async def run_pipeline(
    graph_id: str = GRAPH_ID,
    k: int = K,
    use_llm: bool = True,
    *,
    metrics: PipelineMetrics | None = None,
) -> dict[str, list[str]]:
    """Return {node_id: [up to five concept codes, best first]}."""
    matches = await match_nodes(graph_id, k, use_llm, metrics=metrics)
    return match_codes(matches)


def match_codes(matches: dict[str, list[dict[str, Any]]]) -> dict[str, list[str]]:
    return {node_id: [item["curie"] for item in items] for node_id, items in matches.items()}


def run_and_save_matches(
    graph_id: str,
    k: int = K,
    use_llm: bool = True,
    progress: Callable[[int, int], None] | None = None,
    *,
    results_dir: Path = RESULTS_DIR,
) -> tuple[Path, dict[str, list[dict[str, Any]]]]:
    """Run matching and publish the results and metadata together."""
    graph_id = graph_id.strip()
    metrics = PipelineMetrics()
    errors: dict[str, str] = {}
    started = datetime.now(timezone.utc)
    run_start = perf_counter()
    matches = asyncio.run(match_nodes(graph_id, k, use_llm, progress, errors, metrics=metrics))
    duration_seconds = perf_counter() - run_start
    ended = datetime.now(timezone.utc)
    all_nodes_failed = bool(errors) and len(errors) == len(matches)

    metadata = {
        "status": "error" if all_nodes_failed else "done",
        "mode": "llm" if use_llm else "search",
        "model": MODEL if use_llm else None,
        "LLM_BASED_ONTOLOGIES_SEARCH": LLM_BASED_ONTOLOGIES_SEARCH,
        "ONTOLOGIES": ontology_ids(metrics.ontologies),
        "ontologies": metrics.ontologies,
        "ontology_source": metrics.ontology_source,
        "start_time": started.isoformat(),
        "end_time": ended.isoformat(),
        "duration_seconds": duration_seconds,
        "step_durations_seconds": {
            "graph_loading": metrics.graph_loading_seconds,
            "ontology_selection": metrics.ontology_selection_seconds,
            "query_generation": metrics.query_generation_seconds,
            "ontology_search": metrics.ontology_search_seconds,
            "reranking": metrics.reranking_seconds,
        },
        "graph_id": graph_id,
        "graph_name": metrics.graph_name,
        "node_count": metrics.node_count,
        "covered_node_count": sum(1 for items in matches.values() if items),
        "errors": errors,
    }
    results_json = json.dumps(matches, ensure_ascii=False, indent=2)
    timestamp = started.strftime("%Y%m%dT%H%M%S.%fZ")
    run_dir = results_dir / f"{timestamp}_results_{graph_id}"
    results_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=results_dir) as temporary_dir:
        staged_run = Path(temporary_dir) / run_dir.name
        staged_run.mkdir()
        (staged_run / "results.json").write_text(results_json + "\n", encoding="utf-8")
        metadata_json = json.dumps(metadata, ensure_ascii=False, indent=2)
        (staged_run / "metadata.json").write_text(metadata_json + "\n", encoding="utf-8")
        staged_run.rename(run_dir)
    if all_nodes_failed:
        example_error = next(iter(errors.values()))
        raise RuntimeError(f"Matching failed for every node ({example_error}). See {run_dir / 'metadata.json'}")
    return run_dir, matches


if __name__ == "__main__":
    run_dir, matches = run_and_save_matches(GRAPH_ID)
    print(json.dumps(match_codes(matches), ensure_ascii=False, indent=2))
    print(f"Saved results and metadata to {run_dir}", file=sys.stderr)
