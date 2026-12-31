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
  results/                  pipeline outputs and browser match cache (git-ignored)
  decisions/                approve / reject decisions per graph (git-ignored)
docs/                       project goal and initial brief
scripts/mcp_test.py         standalone check of the OLS MCP server
```

## Run the pipeline

Run these commands from the project root.

1. Set `GRAPH_ID` and the WiLLMa `MODEL` in `app/config.py`. Set `WILLMA_API_KEY` in your environment.
2. Install dependencies in the same Python environment used to run the pipeline: `python -m pip install -r requirements.txt`. `find_matches()` returns an `items` list; each entry's `item` contains `ontologyId`, `curie`, `label`, and `definition`.
3. Run `python -m app.pipeline`. It shows progress for nodes and ontology searches, then prints each node ID with up to five ranked concept codes.

`ONTOLOGIES` in `app/config.py` is the required minimum list. Set `LLM_BASED_ONTOLOGIES_SEARCH = True` to let WiLLMa review the graph and add relevant IDs from the live OLS catalog. `MAX_SELECTED_ONTOLOGIES` caps the total per graph, including the required IDs. For example, `ONTOLOGIES = "SNOMED, MESH, LOINC"` and `MAX_SELECTED_ONTOLOGIES = 5` allow up to two additions. Set the cap at least as high as the number of distinct required IDs. Both the standalone pipeline and web app use the combined list for every node. Setting the flag to `False` or running the web app in search-only mode uses the required list alone.

Runs from the terminal, VS Code's **Debug pipeline.py** launch, or **Find ontology matches** in the web app save two files in `data/results/<UTC start timestamp>_results_<graph id>/` once all nodes have been attempted.

- `results.json` contains the ranked ontology terms by node ID, with their codes, labels, and definitions.
- `metadata.json` records the model (`null` for search-only runs), graph ID and title, UTC start and end times, total processing time, and time spent loading the graph, generating queries, searching OLS (including retries), and reranking. Step durations are in seconds and are summed across nodes.
  It also records the total `node_count` and `covered_node_count`, the number of nodes with at least one ranked concept code.
  `LLM_BASED_ONTOLOGIES_SEARCH` records the configured flag, `ONTOLOGIES` is the full list of IDs used for the run, and `ontology_source` indicates whether WiLLMa added any IDs. `step_durations_seconds.ontology_selection` records time spent on ontology selection.
  The pipeline skips a node after three WiLLMa errors across query generation and reranking, then continues with the next node. The `errors` map records skipped nodes and nodes whose OLS search exhausted its retries. If every node fails, the run still saves both files and reports an error.

## Review matches in the browser

Run `python -m app.server` to open the graph configured in `app/config.py` in your default browser. The terminal also prints the URL, for example `http://127.0.0.1:8000/?id=fcwsac2k`. On the graph page, **Find ontology matches** runs `app.pipeline.match_nodes()` in the background and shows the top five terms next to each node, with approve / reject buttons.

- With `WILLMA_API_KEY` set (in the environment or in `.env` in the project root), the LLM writes each search query and reranks the candidates. Without it, or with `python -m app.server --no-llm`, the node label is the search query and OLS's order is kept.
- The page loads the latest successful run for the graph. Decisions are saved in `data/decisions/<graph id>.json`.
- Some catalog entries have no working OLS embedding search. For example, the default list has previously returned results only from SNOMED CT. The pipeline warns when it skips an ontology whose embedding search failed.

The prompt templates are in `app/prompts.py`. LLM calls use SURF WiLLMa's chat completions API and stream their output to the terminal. Ontology search uses the [OLS MCP server](https://www.ebi.ac.uk/ols4/mcp).
