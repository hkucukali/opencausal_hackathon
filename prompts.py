




# Replace these templates with the project's final prompts.
QUERY_PROMPT = """Write one short ontology search query for this causal graph node.
Use its label, description, relationships, and graph context.
Return only JSON: {{"query": "..."}}

Graph context: {graph_context}
Node: {node}
"""

RERANK_PROMPT = """Rank the supplied ontology candidates for this causal graph node.
Use the node and whole graph context to choose the best fitting concept first.
Return only JSON: {{"codes": ["best_code", "next_code", ...]}}.
Return exactly {limit} distinct codes, all copied exactly from the candidates.

Graph context: {graph_context}
Node: {node}
Candidates: {candidates}
"""