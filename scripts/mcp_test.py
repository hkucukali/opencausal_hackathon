import asyncio
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

OLS_MCP_URL = "https://www.ebi.ac.uk/ols4/api/mcp"


async def find_matches(term: str, ontology: str | None = None, top_k: int = 10):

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

            if not isinstance(models.content[0], TextContent):
                raise TypeError("Expected text content from listEmbeddingModels")

            models_json = json.loads(models.content[0].text)

            model_name = next(
                m["model"]
                for m in models_json
                if m.get("can_embed", False)
            )

            # perform semantic search
            result = await session.call_tool(
                "searchClassesWithEmbeddingModel",
                {
                    "query": term,
                    "model": model_name,
                    "ontologyId": ontology,
                    "pageSize": top_k
                }
            )

            if not isinstance(result.content[0], TextContent):
                raise TypeError("Expected text content from searchClassesWithEmbeddingModel")

            return result.content[0].text


async def main():

    matches = await find_matches(
        term="smoking status, number of cigarettes per day",
        ontology="SNOMED, MESH, LOINC",  # optional
        top_k=3
    )

    print(matches)


if __name__ == "__main__":
    asyncio.run(main())