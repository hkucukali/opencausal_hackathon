




# Replace these templates with the project's final prompts.
QUERY_PROMPT = """Write one short ontology search query for this causal graph node.
Use its label, description, relationships, and graph context.
Return only JSON: {{"query": "..."}}

Graph context: {graph_context}
Node: {node}
"""

RERANK_PROMPT = """Rank the supplied ontology candidates for this causal graph node.
Candidates are JSON with an "items" list. Each list entry has an "item" object
containing only "ontologyId" (source ontology), "curie" (concept code),
"label" (concept name), and "definition" (concept meaning, possibly null).
Use the node and whole graph context to choose the best fitting concept first.
Return only JSON: {{"codes": ["best_curie", "next_curie", ...]}}.
Return exactly {limit} distinct curies, copied exactly from candidates' item.curie values.

Graph context: {graph_context}
Node: {node}
Candidates: {candidates}
"""
