"""
Local server for opencausal_graph_page.html: runs the ontology pipeline and stores review decisions.

    python -m app.server               # LLM query + rerank if WILLMA_API_KEY is set, else OLS search only
    python -m app.server --no-llm      # always OLS search only
    Opens the configured graph in the default browser.

Endpoints (standard library only)
    GET  /                                  the graph page
    GET  /graph/<id>/json/                  CausalJSON, proxied from opencausal.org (avoids the browser's CORS block)
    GET  /api/ontology-matches?graph=<id>   job status + latest saved results
    POST /api/ontology-matches?graph=<id>   start matching that graph in the background
    GET  /api/ontology-decisions?graph=<id> saved approve/reject decisions
    POST /api/ontology-decisions            {"graph_id", "node_id", "term", "state": "approved" | "rejected" | null}
"""

from __future__ import annotations

import argparse
import json
import os
import re
import threading
import traceback
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from .config import GRAPH_ID, LLM_BASED_ONTOLOGIES_SEARCH, MODEL, ONTOLOGIES
from .opencausal_helpers import OpenCausalError, get_graph_json
from .pipeline import RESULTS_DIR, error_text, run_and_save_matches

ROOT = Path(__file__).resolve().parent.parent  # project root
PAGE = ROOT / "app" / "static" / "opencausal_graph_page.html"
DECISIONS_DIR = ROOT / "data" / "decisions"
GRAPH_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# OLS ontologyId -> (display name, bioregistry prefix for links)
ONTOLOGY_NAMES = {
    "snomed": ("SNOMED CT", "snomedct"),
    "mesh": ("MeSH", "mesh"),
    "loinc": ("LOINC", "loinc"),
}

USE_LLM = False
jobs: dict[str, dict] = {}  # graph id -> {"status", "done", "total", "error"}
lock = threading.Lock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Read KEY=value lines from .env into os.environ (existing variables win)."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def first_text(value) -> str | None:
    """OLS gives labels and definitions as a string or a list of strings."""
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str) and v.strip()), None)
    return value.strip() if isinstance(value, str) and value.strip() else None


def to_term(item: dict) -> dict:
    """One OLS candidate item -> the term shape the page shows."""
    ontology_id = (item.get("ontologyId") or "").lower()
    prefix, _, code = item["curie"].partition(":")
    name, link_prefix = ONTOLOGY_NAMES.get(ontology_id, (ontology_id.upper() or prefix, prefix.lower()))
    return {
        "ontology": name,
        "ontologyId": ontology_id,
        "curie": item["curie"],
        "code": code or item["curie"],
        "label": first_text(item.get("label")),
        "definition": first_text(item.get("definition")),
        "url": f"https://bioregistry.io/{link_prefix}:{code}" if code else None,
    }


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------- #
# Matching jobs
# --------------------------------------------------------------------------- #
def run_job(graph_id: str, use_llm: bool) -> None:
    job = jobs[graph_id]

    def progress(done: int, total: int) -> None:
        job["done"], job["total"] = done, total

    try:
        run_and_save_matches(graph_id, use_llm=use_llm, progress=progress, results_dir=RESULTS_DIR)
        job["status"] = "done"
    except BaseException as error:  # anyio wraps MCP failures in exception groups
        traceback.print_exception(error)
        job["status"], job["error"] = "error", error_text(error)


def start_job(graph_id: str) -> dict:
    with lock:
        if jobs.get(graph_id, {}).get("status") != "running":
            jobs[graph_id] = {"status": "running", "done": 0, "total": None, "error": None,
                              "mode": "llm" if USE_LLM else "search"}
            threading.Thread(target=run_job, args=(graph_id, USE_LLM), daemon=True).start()
    return match_status(graph_id)


def latest_result(graph_id: str) -> dict | None:
    for run_dir in sorted(RESULTS_DIR.glob(f"*_results_{graph_id}"), reverse=True):
        if run_dir.name.partition("_results_")[2] != graph_id:
            continue
        metadata = read_json(run_dir / "metadata.json", None)
        if metadata is None or metadata.get("status") == "error":
            continue
        matches = read_json(run_dir / "results.json", None)
        if matches is not None:
            return {
                "graph_id": graph_id,
                "created": metadata["end_time"],
                "mode": metadata["mode"],
                "model": metadata["model"],
                "ontologies": metadata["ontologies"],
                "nodes": {node_id: [to_term(item) for item in items] for node_id, items in matches.items()},
                "errors": metadata["errors"],
            }
    return None


def match_status(graph_id: str) -> dict:
    job = dict(jobs.get(graph_id) or {"status": "none"})
    if job["status"] in ("none", "done"):
        result = latest_result(graph_id)
        if result:
            job.update(status="done", result=result)
    job["llm_available"] = USE_LLM
    return job


# --------------------------------------------------------------------------- #
# Decisions
# --------------------------------------------------------------------------- #
def save_decision(body: dict) -> dict:
    graph_id, node_id, term, state = body.get("graph_id"), body.get("node_id"), body.get("term") or {}, body.get("state")
    if not GRAPH_ID_RE.match(str(graph_id)) or not node_id or not term.get("curie"):
        raise ValueError("graph_id, node_id and term.curie are required")
    if state not in ("approved", "rejected", None):
        raise ValueError('state must be "approved", "rejected" or null')

    path = DECISIONS_DIR / f"{graph_id}.json"
    with lock:
        data = read_json(path, {"graph_id": graph_id, "decisions": {}})
        key = f"{node_id}|{term['curie']}"
        if state is None:
            data["decisions"].pop(key, None)
        else:
            data["decisions"][key] = {
                "node_id": node_id, "state": state, "decided_at": now(),
                "term": {k: term.get(k) for k in ("ontology", "ontologyId", "curie", "code", "label", "url")},
            }
        write_json(path, data)
    return data


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    def send_json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def graph_param(self) -> str | None:
        graph_id = parse_qs(urlparse(self.path).query).get("graph", [""])[0]
        if GRAPH_ID_RE.match(graph_id):
            return graph_id
        self.send_json({"error": "Missing or invalid ?graph=<id>"}, 400)
        return None

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/opencausal_graph_page.html"):
            body = PAGE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif m := re.fullmatch(r"/graph/([A-Za-z0-9_-]+)/json/?", path):
            try:
                self.send_json(get_graph_json(m.group(1)))
            except OpenCausalError as error:
                self.send_json({"error": str(error)}, 404 if "Not found" in str(error) else 502)
        elif path == "/api/ontology-matches":
            if graph_id := self.graph_param():
                self.send_json(match_status(graph_id))
        elif path == "/api/ontology-decisions":
            if graph_id := self.graph_param():
                self.send_json(read_json(DECISIONS_DIR / f"{graph_id}.json", {"graph_id": graph_id, "decisions": {}}))
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/ontology-matches":
            if graph_id := self.graph_param():
                self.send_json(start_job(graph_id), 202)
        elif path == "/api/ontology-decisions":
            try:
                length = int(self.headers.get("Content-Length") or 0)
                self.send_json(save_decision(json.loads(self.rfile.read(length) or b"{}")))
            except (ValueError, json.JSONDecodeError) as error:
                self.send_json({"error": str(error)}, 400)
        else:
            self.send_json({"error": "Not found"}, 404)

    def log_message(self, fmt, *args) -> None:
        if "/api/ontology-matches" in self.path and self.command == "GET":
            return  # the page polls this every few seconds
        super().log_message(fmt, *args)


def main() -> None:
    global USE_LLM
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-llm", action="store_true", help="skip WiLLMa: search OLS with the node label only")
    args = parser.parse_args()

    load_dotenv()
    USE_LLM = not args.no_llm and bool(os.environ.get("WILLMA_API_KEY"))
    mode = f"LLM query + rerank with {MODEL}" if USE_LLM else "OLS search only (no WILLMA_API_KEY, or --no-llm)"
    host = "127.0.0.1"
    with ThreadingHTTPServer((host, args.port), Handler) as server:
        query = urlencode({"id": GRAPH_ID.strip()})
        url = f"http://{host}:{server.server_port}/?{query}"
        ontologies = ONTOLOGIES
        if USE_LLM and LLM_BASED_ONTOLOGIES_SEARCH:
            ontologies = f"{ONTOLOGIES} (required, with optional additions from WiLLMa)"
        print(f"Ontology matching: {mode}; ontologies: {ontologies}")
        print(f"Open {url}")
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        server.serve_forever()


if __name__ == "__main__":
    main()
