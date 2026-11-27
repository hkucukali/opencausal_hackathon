import os
import json
import urllib.request
from config import MODEL


def ask_llm(prompt: str) -> dict:
    """Call the OpenAI Responses API and parse the model's JSON answer."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set OPENAI_API_KEY before running the pipeline")

    body = json.dumps({"model": MODEL, "input": prompt}).encode("utf-8")
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        result = json.load(response)

    text = "".join(
        part["text"]
        for item in result["output"]
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    )
    return json.loads(text)