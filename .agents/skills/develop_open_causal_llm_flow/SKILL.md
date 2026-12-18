---
name: develop_open_causal_llm_flow
description: Prepare for and implement development work in the Open Causal ontology-mapping repository. Use when starting or resuming work on its CausalJSON graph helpers, WiLLMa prompts or ranking, OLS MCP retrieval, local review page, or cached matches and reviewer decisions.
---

# Develop the Open Causal ontology-mapping flow

## Start each task

1. From the project root, read `README.md`, check `git status --short`, and inspect any existing diff relevant to the request. Locate the active checkout by its `app/pipeline.py`, `app/server.py`, and `app/static/opencausal_graph_page.html` if needed.
2. Trace the requested behavior through the relevant files below and check its callers. Use the current code for defaults and contracts. `docs/initialize-agentic-approach.txt` records the original brief, and `docs/goal.png` shows the original review interface goal.
3. If the user already gave a development task, proceed from the confirmed entry point. If they invoked this skill just to get ready, give a short handoff with the working tree state, where the likely work would start, and what can be verified locally, then ask for the change they want to make.

## Find and preserve the relevant contracts

- **Graph input.** `app/opencausal_helpers.py` fetches CausalJSON from Open Causal and derives graph metadata and per-node context in Python. Reuse the fetched document for `get_graph_context()` and `list_nodes()`. Key results by stable node IDs. Keep incoming and outgoing directed edges in `caused_by` and `causes`, with other edge types in `other_relationships`.
- **Shared flow.** `app/pipeline.py::match_nodes()` takes a graph ID, builds one query per node, awaits OLS search, and optionally reranks the returned items. `app/config.py` holds the graph ID, WiLLMa model, candidate count (currently 20), and ontology list. `match_nodes()` returns ranked candidate items per node for the browser. `run_pipeline()` projects those items to CURIEs for the CLI. Both return up to five results per node. With `use_llm=False`, use the node label and preserve the order returned by `find_matches()`.
- **Prompt and model changes.** Pair edits in `app/prompts.py` with the parser and validation in `app/pipeline.py`. The query contract is `{"query": "..."}` with a nonblank string. The rerank contract is `{"codes": [...]}` containing exactly the requested number of distinct CURIEs copied from the candidates. An empty candidate list skips reranking. `app/utils_llm.py` reads `WILLMA_API_KEY`, streams the WiLLMa response, and parses the combined answer as JSON.
- **Candidate retrieval.** `app/matching.py::find_matches()` discovers an embedding model over OLS MCP and normalizes the response to `{"items": [{"item": {"ontologyId": ..., "curie": ..., "label": ..., "definition": ...}}]}`. It interleaves ontology results, deduplicates by CURIE, and caps the combined list at `top_k`. It tolerates an individual ontology failure and raises when every requested ontology fails. The pipeline retries failed searches and can report per-node errors to the web job. The README records past MeSH and LOINC availability issues. Use actual service responses if a task depends on current coverage.
- **Review and persistence.** `app/server.py` serves the single-file graph page and proxies graph JSON. The page starts and polls jobs through `/api/ontology-matches?graph=<id>` and loads and saves review decisions through `/api/ontology-decisions`. The server converts ranked items to display terms and caches results at `data/results/<graph id>.json`. Approvals and rejections live at `data/decisions/<graph id>.json`, keyed by `node_id|curie` within the graph. A null state undoes a decision. When changing API payloads, job status, or term fields, check the inline JavaScript and existing JSON files or representative fixtures. A rerun replaces cached matches while retaining reviewer decisions.

## Verify the changed path

- Use the same Python environment for imports and entry points. If dependencies are missing, the repo installs them with `python -m pip install -r requirements.txt`.
- For a local logic check, use a small CausalJSON fixture and stub the external calls at the boundary the change touches. For prompt or ranking work, exercise both model and search-only paths as appropriate, including the empty-candidate case or invalid CURIEs when relevant. For review changes, use temporary result and decision directories and check the affected behavior after a reload or rerun.
- For a live CLI check, set `WILLMA_API_KEY` in the process environment, confirm the configured graph, and run `python -m app.pipeline`. The CLI reads the key from the environment. The server also loads a root `.env` at startup. Check key availability without printing its value.
- Run `python -m app.server --no-llm` and open `http://127.0.0.1:8000/?id=<graph id>` to check the review flow without WiLLMa. This still needs Open Causal for uncached graph data and OLS for a new matching run. Omit `--no-llm` to exercise WiLLMa with a key present. Run `scripts/mcp_test.py` with `python -m scripts.mcp_test` for a standalone live OLS diagnostic. For application response handling, exercise `app.matching.find_matches()`.
