# Open Causal ontology mapping

Maps each node of an [Open Causal](https://opencausal.org) graph to ranked concepts from standard ontologies.

[View the workflow diagram](docs/workflow.md).

## Project layout

```
app/                        the application (a Python package)
  config.py                 graph id, WiLLMa model, K, ontologies
  prompts.py                LLM prompt templates
  pipeline.py               query -> OLS search -> rerank, for every node
  matching.py               semantic ontology search through the OLS MCP server
  opencausal_helpers.py     Open Causal API helpers
  utils_llm.py              SURF WiLLMa chat completions client
  server.py                 local web server for reviewing matches
  static/                   the graph review page
data/
  graph_ids.txt             snapshot of the graph ids on Open Causal (git-ignored)
  results/                  cached matches per graph (git-ignored)
  decisions/                approve / reject decisions per graph (git-ignored)
docs/                       project goal and initial brief
scripts/mcp_test.py         standalone check of the OLS MCP server
```

## Run the pipeline

Run these commands from the project root.

1. Set `GRAPH_ID` and the WiLLMa `MODEL` in `app/config.py`. Set `WILLMA_API_KEY` in your environment.
2. Install dependencies in the same Python environment used to run the pipeline: `python -m pip install -r requirements.txt`. `find_matches()` returns an `items` list; each entry's `item` contains `ontologyId`, `curie`, `label`, and `definition`.
3. Run `python -m app.pipeline`. It shows progress for nodes and ontology searches, then prints each node ID with up to five ranked concept codes.

## Review matches in the browser

Run `python -m app.server` and open `http://127.0.0.1:8000/?id=<graph id>`. On the graph page, **Find ontology matches** runs `app.pipeline.match_nodes()` in the background and shows the top five terms next to each node, with approve / reject buttons.

- With `WILLMA_API_KEY` set (in the environment or in `.env` in the project root), the LLM writes each search query and reranks the candidates. Without it, or with `python -m app.server --no-llm`, the node label is the search query and OLS's order is kept.
- Results are cached in `data/results/<graph id>.json`. Decisions are saved in `data/decisions/<graph id>.json`.
- OLS embedding search currently fails for MeSH and has no LOINC, so these ontologies are skipped with a warning and only SNOMED CT matches come back.

The prompt templates are in `app/prompts.py`. LLM calls use SURF WiLLMa's chat completions API and stream their output to the terminal. Ontology search uses the [OLS MCP server](https://www.ebi.ac.uk/ols4/mcp).
