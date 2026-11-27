# Open Causal ontology mapping

1. Set `GRAPH_ID` in `config.py` and set the `OPENAI_API_KEY` environment variable.
2. Implement `find_matches(query, k)` in `matching.py`. Return up to `k` dictionaries with at least `code` and `name` string fields.
3. Run `python run_pipeline.py`. It prints each node ID with up to five ranked concept codes.

The prompt templates are in `run_pipeline.py`. The code uses the Python standard library and the [OpenAI Responses API](https://platform.openai.com/docs/api-reference/responses/create).
