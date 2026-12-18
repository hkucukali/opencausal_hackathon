# Open Causal ontology-mapping workflow

```mermaid
flowchart TD
    subgraph entry["Entry points"]
        cli["CLI<br/>python -m app.pipeline<br/>Graph ID from app/config.py"]
        browser["Browser review page<br/>Graph ID from ?id= or the form"]
        job["Find ontology matches<br/>Starts a background job"]
        browser --> job
    end

    openCausalApi["Open Causal API<br/>Published graph in CausalJSON"]

    subgraph pipeline["Shared pipeline (match_nodes())"]
        context["Load graph metadata and nodes<br/>Collect labels, descriptions and relationships"]
        mode{"WiLLMa enabled?"}
        query["WiLLMa writes one query<br/>from the node and graph context"]
        label["Use the node label as the query"]
        search["OLS MCP embedding search<br/>Merge and deduplicate up to 20 candidates by default"]
        rerank{"WiLLMa enabled<br/>and candidates found?"}
        rank["WiLLMa reranks candidate CURIEs<br/>using the node and graph context"]
        keep["Keep the search order<br/>or return an empty list"]
        matches["Up to five ranked matches per node ID"]

        context --> mode
        mode -->|Yes| query
        mode -->|No| label
        query --> search
        label --> search
        search --> rerank
        rerank -->|Yes| rank
        rerank -->|No| keep
        rank --> matches
        keep --> matches
    end

    cli -->|LLM mode| context
    job -->|LLM or search-only mode| context
    openCausalApi --> context
    openCausalApi -->|Local server proxies graph JSON| browser

    matches -->|CLI| stdout["Print ranked CURIEs as JSON"]
    matches -->|Web job| cache[("Cached display terms<br/>data/results/GRAPH_ID.json")]
    job -.->|Browser polls job status| review["Display and review terms<br/>Approve, reject or undo"]
    cache --> review
    review <-->|Save and reload| decisions[("Reviewer decisions<br/>data/decisions/GRAPH_ID.json")]

    classDef service fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e
    classDef storage fill:#f0fdf4,stroke:#15803d,color:#14532d
    class openCausalApi,query,search,rank service
    class cache,decisions storage
```

The browser uses WiLLMa when `WILLMA_API_KEY` is available and `--no-llm` is absent. The default CLI command requires the key. The configured ontology list is SNOMED CT, MeSH and LOINC. OLS searches each ontology independently and can return candidates from those that succeed.

Each node's OLS search gets up to three attempts. If retries are exhausted, the CLI raises the error. The web job reports individual node failures alongside successful matches and fails the job if every node's search fails.

On page load, the browser restores saved decisions and any cached results, or resumes polling a running job. Rerunning matching replaces the results cache. Decisions are stored separately per graph, node ID and CURIE.
