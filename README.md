# Open Causal ontology mapping

1. Set `GRAPH_ID` and the WiLLMa `MODEL` in `config.py`. Set `WILLMA_API_KEY` in your environment.
2. Install dependencies in the same Python environment used to run the pipeline: `python -m pip install -r requirements.txt`. `find_matches()` returns an `items` list; each entry's `item` contains `ontologyId`, `curie`, `label`, and `definition`.
3. Run `python run_pipeline.py`. It shows progress for nodes and ontology searches, then prints each node ID with up to five ranked concept codes.

## Review matches in the browser

Run `python server.py` and open `http://127.0.0.1:8000/?id=<graph id>`. On the graph page, **Find ontology matches** runs `run_pipeline.match_nodes()` in the background and shows the top five terms next to each node, with approve / reject buttons.

- With `WILLMA_API_KEY` set (in the environment or in `.env`), the LLM writes each search query and reranks the candidates. Without it, or with `python server.py --no-llm`, the node label is the search query and OLS's order is kept.
- Results are cached in `results/<graph id>.json` (git-ignored). Decisions are saved in `decisions/<graph id>.json`.
- OLS embedding search currently fails for MeSH and has no LOINC, so these ontologies are skipped with a warning and only SNOMED CT matches come back.

The prompt templates are in `prompts.py`. LLM calls use SURF WiLLMa's chat completions API and stream their output to the terminal. Ontology search uses the [OLS MCP server](https://www.ebi.ac.uk/ols4/mcp).
