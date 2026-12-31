"""Graph and SURF WiLLMa model to use."""

GRAPH_ID = "nko91sxq"
MODEL = "openai/gpt-oss-120b"
K = 20

# When enabled with WiLLMa, add relevant ontologies from the OLS catalog for each graph.
LLM_BASED_ONTOLOGIES_SEARCH = True
MAX_SELECTED_ONTOLOGIES = 5  # Maximum total per graph, including ONTOLOGIES.
ONTOLOGIES = "SNOMED, MESH, LOINC"  # Required minimum list. WiLLMa can only add to it.
