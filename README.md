# Open Causal ontology mapping

1. Set `GRAPH_ID` and the WiLLMa `MODEL` in `config.py`. Set `WILLMA_API_KEY` in your environment.
2. Install dependencies in the same Python environment used to run the pipeline: `python -m pip install -r requirements.txt`. `find_matches()` returns an `items` list; each entry's `item` contains `ontologyId`, `curie`, `label`, and `definition`.
3. Run `python run_pipeline.py`. It shows progress for nodes and ontology searches, then prints each node ID with up to five ranked concept codes.

The prompt templates are in `prompts.py`. LLM calls use SURF WiLLMa's chat completions API and stream their output to the terminal. Ontology search uses the [OLS MCP server](https://www.ebi.ac.uk/ols4/mcp).
