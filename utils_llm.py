"""Call the configured model through the local LM Studio server."""

import json
import subprocess
import sys
import urllib.request
from functools import lru_cache

from config import MODEL


def _lms(*args: str) -> str:
    return subprocess.run(
        ["lms", *args], capture_output=True, text=True, check=True, timeout=600
    ).stdout


@lru_cache(maxsize=1)
def _server_url() -> str:
    status = json.loads(_lms("server", "status", "--json", "--quiet"))
    if not status["running"]:
        _lms("server", "start")
        status = json.loads(_lms("server", "status", "--json", "--quiet"))

    loaded = json.loads(_lms("ps", "--json"))
    if not any(model.get("identifier") == MODEL for model in loaded):
        _lms("load", MODEL, "--identifier", MODEL, "--yes")

    return f"http://127.0.0.1:{status['port']}/v1/responses"


def ask_llm(prompt: str) -> dict:
    """Stream LM Studio's output to the terminal and return its JSON answer."""
    print(f"\nLLM input:\n{prompt}\n", file=sys.stderr, flush=True)
    body = json.dumps({"model": MODEL, "input": prompt, "stream": True}).encode("utf-8")
    request = urllib.request.Request(
        _server_url(),
        data=body,
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    chunks = []
    print("LLM stream:", file=sys.stderr, flush=True)
    with urllib.request.urlopen(request, timeout=600) as response:
        for raw_line in response:
            line = raw_line.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            if not data:
                continue
            event = json.loads(data)
            event_type = event.get("type")
            if event_type in {
                "response.output_text.delta",
                "response.reasoning_text.delta",
                "response.reasoning_summary_text.delta",
            }:
                delta = event["delta"]
                print(delta, end="", file=sys.stderr, flush=True)
                if event_type == "response.output_text.delta":
                    chunks.append(delta)
            elif event_type == "response.failed":
                raise RuntimeError(f"LM Studio response failed: {event.get('response', {}).get('error')}")
            elif event_type == "error":
                raise RuntimeError(f"LM Studio stream error: {event.get('message', event)}")

    print(file=sys.stderr, flush=True)
    if not chunks:
        raise RuntimeError("LM Studio returned no output text")
    return json.loads("".join(chunks))
