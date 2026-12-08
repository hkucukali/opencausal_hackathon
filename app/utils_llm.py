"""Call the SURF WiLLMa chat completions API."""

import json
import os
import sys
import urllib.request

from .config import MODEL

API_URL = "https://api.willma.surf.nl/v1/chat/completions"


def ask_llm(prompt: str) -> dict:
    """Stream WiLLMa's output to the terminal and return its JSON answer."""
    api_key = os.environ.get("WILLMA_API_KEY")
    if not api_key:
        raise RuntimeError("Set WILLMA_API_KEY before running the pipeline")

    print(f"\nLLM input:\n{prompt}\n", file=sys.stderr, flush=True)
    body = json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
    }).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
    )
    chunks = []
    print("LLM stream:", file=sys.stderr, flush=True)
    with urllib.request.urlopen(request, timeout=600) as response:
        for raw_line in response:
            if not raw_line.startswith(b"data:"):
                continue
            data = raw_line[5:].strip()
            if data == b"[DONE]":
                break
            if not data:
                continue
            event = json.loads(data)
            if "error" in event:
                raise RuntimeError(f"WiLLMa stream error: {event['error']}")
            for choice in event.get("choices", []):
                delta = choice.get("delta") or {}
                reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning:
                    print(reasoning, end="", file=sys.stderr, flush=True)
                content = delta.get("content")
                if content:
                    print(content, end="", file=sys.stderr, flush=True)
                    chunks.append(content)

    print(file=sys.stderr, flush=True)
    if not chunks:
        raise RuntimeError("WiLLMa returned no output text")
    return json.loads("".join(chunks))
