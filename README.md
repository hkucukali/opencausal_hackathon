# Open Causal ontology mapping

1. Set `GRAPH_ID` in `config.py`. The configured model is the local Qwen3.5-9B GGUF in `D:\Users\motten\.lmstudio\models\lmstudio-community\Qwen3.5-9B-GGUF`.
2. Install dependencies in the same Python environment used to run the pipeline: `python -m pip install -r requirements.txt`. `find_matches()` returns an `items` list; each entry's `item` contains `ontologyId`, `curie`, `label`, and `definition`.
3. Run `python run_pipeline.py`. It shows progress for nodes and ontology searches, then prints each node ID with up to five ranked concept codes.

The prompt templates are in `prompts.py`. The pipeline starts the [LM Studio local server](https://lmstudio.ai/docs/cli/serve/server-start), loads the configured model if needed, and calls its [Responses endpoint](https://lmstudio.ai/docs/developer/openai-compat/responses). Ontology search uses the [OLS MCP server](https://www.ebi.ac.uk/ols4/mcp).
