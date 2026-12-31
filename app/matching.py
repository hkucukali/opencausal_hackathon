"""Semantic ontology search through the OLS MCP server."""

import json
import sys
from itertools import count
from typing import Any
from urllib.request import urlopen

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from tqdm import tqdm

OLS_MCP_URL = "https://www.ebi.ac.uk/ols4/api/mcp"
OLS_ONTOLOGIES_URL = "https://www.ebi.ac.uk/ols4/api/ontologies"


def get_ontology_catalog() -> dict[str, dict[str, str]]:
    """Fetch every page of the OLS catalog with compact descriptions for selection."""
    catalog = {}
    for page in count():
        with urlopen(f"{OLS_ONTOLOGIES_URL}?size=100&page={page}", timeout=30) as response:
            data = json.load(response)
        for entry in data.get("_embedded", {}).get("ontologies", []):
            ontology_id = entry["ontologyId"]
            config = entry.get("config") or {}
            catalog[ontology_id] = {
                "title": config.get("title") or ontology_id,
                "description": " ".join((config.get("description") or "").split())[:240],
            }
        if page + 1 >= data["page"]["totalPages"]:
            break
    if not catalog:
        raise ValueError("OLS returned an empty ontology catalog")
    return catalog


def _candidates(text: str, ontology: str) -> list[dict[str, dict[str, Any]]]:
    data = json.loads(text)
    if isinstance(data, dict):
        for key in ("elements", "results", "classes", "items"):
            if key in data:
                data = data[key]
                break
        else:
            embedded = data.get("_embedded", {})
            data = embedded.get("terms", embedded.get("classes"))
    if not isinstance(data, list):
        raise ValueError("Unexpected OLS search response: expected a list of classes")

    matches = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        item = entry.get("item", entry)
        if not isinstance(item, dict) or not item.get("curie") or not item.get("label"):
            continue
        matches.append({"item": {
            "ontologyId": item.get("ontologyId") or ontology,
            "curie": item["curie"],
            "label": item["label"],
            "definition": item.get("definition"),
        }})
    return matches


def ontology_ids(ontologies: str) -> list[str]:
    """Normalize comma-separated ontology IDs in search order."""
    return list(dict.fromkeys(value.strip().lower() for value in ontologies.split(",") if value.strip()))


async def find_matches(term: str, ontology: str | None = None, top_k: int = 20) -> dict[str, list[dict[str, dict[str, Any]]]]:
    """Return {"items": [{"item": {...}}]} with up to top_k candidates."""
    if top_k < 1:
        raise ValueError("top_k must be positive")
    ontologies = ontology_ids(ontology or "") or [None]

    async with streamable_http_client(OLS_MCP_URL) as (
        read_stream,
        write_stream,
    ):

        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # discover a usable embedding model
            models = await session.call_tool(
                "listEmbeddingModels",
                {}
            )

            if not models.content or not isinstance(models.content[0], TextContent):
                raise TypeError("Expected text content from listEmbeddingModels")

            models_json = json.loads(models.content[0].text)

            model_name = next(
                m["model"]
                for m in models_json
                if m.get("can_embed", False)
            )

            groups = []
            failures = []
            for ontology_id in tqdm(ontologies, desc="Ontologies", unit="ontology", leave=False):
                arguments = {
                    "query": term,
                    "model": model_name,
                    "pageSize": top_k,
                }
                if ontology_id:
                    arguments["ontologyId"] = ontology_id
                try:
                    result = await session.call_tool("searchClassesWithEmbeddingModel", arguments)
                    if not result.content or not isinstance(result.content[0], TextContent):
                        raise TypeError("Expected text content from searchClassesWithEmbeddingModel")
                    groups.append(_candidates(result.content[0].text, ontology_id or "all"))
                except Exception as error:
                    # One unsupported ontology (OLS has no embedding search for some) shouldn't sink the rest.
                    print(f"\nSkipping ontology {ontology_id or 'all'}: {error}", file=sys.stderr, flush=True)
                    failures.append(ontology_id or "all")

            if len(failures) == len(ontologies):
                raise RuntimeError(f"OLS search failed for every ontology: {', '.join(failures)}")

            matches = []
            seen = set()
            for index in range(top_k):
                for group in groups:
                    if index < len(group) and group[index]["item"]["curie"] not in seen:
                        candidate = group[index]
                        matches.append(candidate)
                        seen.add(candidate["item"]["curie"])
                        if len(matches) == top_k:
                            return {"items": matches}
            return {"items": matches}
