#!/usr/bin/env python3
from __future__ import annotations

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from typing import Any
import argparse
import json
import math
import os
import sqlite3

import numpy as np

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "vertical.json").read_text())
LIVE = ROOT / "field" / "live_index"
STATE = json.loads((LIVE / "state.json").read_text())

DIM = int(STATE.get("dim") or 72)
COUNT = int(STATE.get("count") or 0)
EMBED_URL = os.environ.get(
    "ARBITER_EMBED_URL",
    "http://127.0.0.1:8000/v1/embed",
)

VECTORS = np.memmap(
    LIVE / "vectors.f32",
    dtype="<f4",
    mode="r",
    shape=(COUNT, DIM),
)
NORMS = np.memmap(
    LIVE / "norms.f32",
    dtype="<f4",
    mode="r",
    shape=(COUNT,),
)

def vector_from(value: Any):
    if isinstance(value, list):
        if (
            len(value) == DIM
            and all(isinstance(item, (int, float)) for item in value)
        ):
            return value
        if value:
            return vector_from(value[0])

    if isinstance(value, dict):
        for key in (
            "embedding",
            "embeddings",
            "vector",
            "vectors",
            "data",
            "result",
            "results",
        ):
            if key in value:
                found = vector_from(value[key])
                if found is not None:
                    return found

    return None

def embed(text: str) -> np.ndarray:
    payloads = [
        {"texts": [text]},
        {"input": [text]},
        {"text": text},
        {"inputs": [text]},
    ]
    last_error = None

    for payload in payloads:
        request = Request(
            EMBED_URL,
            data=json.dumps(payload).encode(),
            headers={
                "content-type": "application/json",
                "accept": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=90) as response:
                data = json.load(response)

            vector = vector_from(data)

            if vector is None:
                continue

            output = np.asarray(vector, dtype=np.float32)

            if output.shape == (DIM,):
                return output
        except Exception as error:
            last_error = error

    raise RuntimeError(
        f"ARBITER query embedding unavailable: {last_error!r}"
    )

def search(text: str, limit: int, offset: int):
    query = embed(text)
    query_norm = float(np.linalg.norm(query))

    if not math.isfinite(query_norm) or query_norm <= 0:
        raise RuntimeError("ARBITER returned a zero query vector")

    wanted = min(COUNT, max(1, limit + offset))
    scores = np.empty(COUNT, dtype=np.float32)

    for start in range(0, COUNT, 100000):
        end = min(COUNT, start + 100000)
        dots = np.asarray(
            VECTORS[start:end] @ query,
            dtype=np.float32,
        )
        denominators = (
            np.asarray(NORMS[start:end], dtype=np.float32)
            * query_norm
        )
        np.divide(
            dots,
            denominators,
            out=dots,
            where=denominators > 0,
        )
        dots[denominators <= 0] = -np.inf
        scores[start:end] = dots

    if wanted >= COUNT:
        candidates = np.argsort(scores)[::-1]
    else:
        candidates = np.argpartition(
            scores,
            COUNT - wanted,
        )[COUNT - wanted:]
        candidates = candidates[
            np.argsort(scores[candidates])[::-1]
        ]

    selected = candidates[offset:offset + limit]

    connection = sqlite3.connect(
        f"file:{LIVE / 'metadata.sqlite3'}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row

    rows_by_id = {}

    if len(selected):
        placeholders = ",".join("?" for _ in selected)
        rows = connection.execute(
            f"SELECT * FROM items WHERE row_id IN ({placeholders})",
            [int(value) for value in selected],
        )
        rows_by_id = {
            int(row["row_id"]): row
            for row in rows
        }

    results = []

    for rank, local_id in enumerate(
        selected,
        start=offset + 1,
    ):
        row = rows_by_id.get(int(local_id))

        if row is None:
            continue

        extra = {}

        if row["extra_json"]:
            try:
                parsed = json.loads(row["extra_json"])
                if isinstance(parsed, dict):
                    extra = parsed
            except Exception:
                pass

        result = dict(extra)

        core = {
            "id": (
                row["source_id"]
                or f"{CONFIG['slug']}:{local_id}"
            ),
            "source_id": row["source_id"],
            "source": row["source"],
            "type": row["type"],
            "title": row["title"],
            "year": row["year"],
            "external_url": row["external_url"],
            "publisher": row["publisher"],
            "availability": row["availability"],
            "overview": row["overview"],
            "imageUrl": row["image_url"],
            "posterPath": row["poster_path"],
            "backdropPath": row["backdrop_path"],
            "global_row_id": row["global_row_id"],
            "vertical": CONFIG["slug"],
            "renderer": CONFIG["renderer"],
            "rank": rank,
            "score": float(scores[int(local_id)]),
            "resonance": float(scores[int(local_id)]),
        }

        if row["genres_json"]:
            try:
                core["genres"] = json.loads(row["genres_json"])
            except Exception:
                core["genres"] = row["genres_json"]

        for key, value in core.items():
            if value not in (None, ""):
                result[key] = value

        results.append(result)

    connection.close()

    return {
        "ok": True,
        "query": text,
        "vertical": CONFIG["slug"],
        "product": CONFIG["name"],
        "count": len(results),
        "field_count": COUNT,
        "dim": DIM,
        "use_freq": True,
        "results": results,
    }

class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(
            *args,
            directory=str(ROOT),
            **kwargs,
        )

    def send_json(self, status: int, payload: object):
        raw = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode()
        self.send_response(status)
        self.send_header(
            "content-type",
            "application/json; charset=utf-8",
        )
        self.send_header(
            "content-length",
            str(len(raw)),
        )
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        route = self.path.split("?", 1)[0]

        if route in {
            "/api/manifest",
            "/field/v1/manifest",
            "/api/health",
        }:
            self.send_json(
                200,
                {
                    "ok": True,
                    "schema_version": 2,
                    "vertical": CONFIG["slug"],
                    "product": CONFIG["name"],
                    "domain": CONFIG["domain"],
                    "renderer": CONFIG["renderer"],
                    "count": COUNT,
                    "dim": DIM,
                    "use_freq": True,
                    "index": "dedicated",
                    "sources": CONFIG.get("sources", []),
                },
            )
            return

        super().do_GET()

    def do_POST(self):
        route = self.path.split("?", 1)[0]

        if route not in {
            "/api/search",
            "/field/v1/search",
        }:
            self.send_json(404, {"error": "not found"})
            return

        try:
            size = int(
                self.headers.get("content-length")
                or 0
            )
            body = json.loads(self.rfile.read(size))
            text = str(
                body.get("text")
                or body.get("query")
                or body.get("q")
                or ""
            ).strip()

            if not text:
                raise ValueError("text is required")

            limit = max(
                1,
                min(
                    100,
                    int(
                        body.get("k")
                        or body.get("limit")
                        or 24
                    ),
                ),
            )
            offset = max(
                0,
                int(body.get("offset") or 0),
            )

            self.send_json(
                200,
                search(text, limit, offset),
            )
        except Exception as error:
            self.send_json(
                500,
                {
                    "error": "dedicated vertical search failed",
                    "detail": repr(error),
                },
            )

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    server = ThreadingHTTPServer(
        (args.host, args.port),
        Handler,
    )
    print(
        f"{CONFIG['name']} · dedicated {COUNT:,}-object field · "
        f"http://{args.host}:{args.port}",
        flush=True,
    )
    server.serve_forever()

if __name__ == "__main__":
    main()
