#!/usr/bin/env python
# /// script
# requires-python = ">=3.10"
# dependencies = ["fastmcp>=2.2.0"]
# ///

"""
zbMATH Open MCP server using FastMCP.

Exposes a small, high‑value subset of the zbMATH Open REST API:

- Documents:
  - search_documents(query, page=0, limit=25)
  - get_document(document_id)
- Authors:
  - search_authors(query, page=0, limit=25)
  - get_author(author_code)
- MSC classifications:
  - search_msc(query, page=0, limit=25)
  - get_msc(msc_code)
- Software:
  - search_software(query, page=0, limit=25)
  - get_software(software_id)

All searches use the zbMATH "syntax search" endpoints (the `_search` routes) so
you can combine fields like `au:`, `ti:`, `cc:` etc. See zbMATH docs for details.

Environment:
- ZBMATH_API_BASE_URL (optional): override the API base URL
  (default: https://api.zbmath.org)

Transports:
- Default: stdio (MCP stdio)
- With --http flag: Streamable HTTP (mcp.run(transport="http", ...))

Usage examples with uv:

    uv run zbmath_mcp.py
    uv run zbmath_mcp.py -- --http --host 0.0.0.0 --port 8000

Note: zbMATH Open content is licensed under CC-BY-SA 4.0 and subject to
their Terms and Conditions: https://api.zbmath.org/static/terms-and-conditions.html
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict, Optional
from urllib import error, parse, request

from fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_BASE_URL = "https://api.zbmath.org"
ZBMATH_BASE_URL = os.getenv("ZBMATH_API_BASE_URL", DEFAULT_BASE_URL).rstrip("/")

USER_AGENT = "zbmath-fastmcp-server/1.0"


# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------


def _zbmath_get(path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Perform a GET request against the zbMATH Open API and return decoded JSON.

    Raises RuntimeError on HTTP/network errors with a short diagnostic message.
    """
    base = ZBMATH_BASE_URL
    if not base.startswith("http://") and not base.startswith("https://"):
        raise RuntimeError(
            f"Invalid ZBMATH_API_BASE_URL '{base}'; must start with http:// or https://"
        )

    url = f"{base}{path}"
    if params:
        # Convert all values to str; zbMATH expects typical query-string values.
        flat_params = {k: str(v) for k, v in params.items() if v is not None}
        query = parse.urlencode(flat_params)
        url = f"{url}?{query}"

    req = request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )

    try:
        with request.urlopen(req, timeout=15) as resp:
            status = getattr(resp, "status", 200)
            body_bytes = resp.read()
    except error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")
        snippet = body.strip().replace("\n", " ")[:200]
        raise RuntimeError(
            f"HTTP error from zbMATH API ({e.code} {e.reason}): {snippet}"
        ) from e
    except error.URLError as e:
        raise RuntimeError(f"Network error contacting zbMATH API: {e.reason}") from e

    if status != 200:
        body = body_bytes.decode("utf-8", errors="ignore")
        snippet = body.strip().replace("\n", " ")[:200]
        raise RuntimeError(f"zbMATH API returned HTTP {status}: {snippet}")

    try:
        return json.loads(body_bytes.decode("utf-8"))
    except json.JSONDecodeError as e:
        raise RuntimeError("Failed to decode JSON response from zbMATH API") from e


def _normalize_pagination(page: int, limit: int) -> Dict[str, int]:
    """Clamp pagination to sensible bounds for zbMATH (`results_per_page` max 100)."""
    if page < 0:
        page = 0
    if limit < 1:
        limit = 1
    if limit > 100:
        limit = 100
    return {"page": page, "results_per_page": limit}


# ---------------------------------------------------------------------------
# FastMCP server and tools
# ---------------------------------------------------------------------------

mcp = FastMCP("zbmath-open")


# ----------------------------- Documents -----------------------------------


@mcp.tool
def search_documents(query: str, page: int = 0, limit: int = 25) -> Dict[str, Any]:
    """
    Search zbMATH documents using the zbMATH syntax search.

    This wraps GET /v1/document/_search with parameters:
      - search_string = query
      - page (0-based)
      - results_per_page (1–100, clamped from `limit`)

    Examples of valid query syntax (see zbMATH docs for full details):
      - "Geometry"
      - "au: Wiles & ti: Fermat"
      - "cc:*35 ! any:elliptic"
      - "py: 2000-2015 cc:(94A | 11T)"

    Returns the raw JSON response from zbMATH, including `result` and `status`.
    """
    if not query.strip():
        raise ValueError("query must be a non-empty string")

    pagination = _normalize_pagination(page, limit)
    params = {
        "search_string": query,
        **pagination,
    }
    return _zbmath_get("/v1/document/_search", params)


@mcp.tool
def get_document(document_id: str) -> Dict[str, Any]:
    """
    Retrieve a single document by zbMATH ID.

    Wraps GET /v1/document/{id}.

    `document_id` can be any zbMATH Open document identifier accepted by the API,
    e.g. "6383667".
    """
    document_id = document_id.strip()
    if not document_id:
        raise ValueError("document_id must be non-empty")

    path = f"/v1/document/{parse.quote(document_id)}"
    return _zbmath_get(path)


# ----------------------------- Authors -------------------------------------


@mcp.tool
def search_authors(query: str, page: int = 0, limit: int = 25) -> Dict[str, Any]:
    """
    Search authors using the zbMATH author syntax search.

    Wraps GET /v1/author/_search with:
      - search_string = query
      - page, results_per_page

    Example query patterns:
      - "Simon Donald*"
      - "ln: Donald* fn: Simon"
      - "au: Helga Bunke"
      - "(en:MGP | wikidata) ln:a*"

    Returns the raw JSON `ResultSearch` payload from zbMATH.
    """
    if not query.strip():
        raise ValueError("query must be a non-empty string")

    pagination = _normalize_pagination(page, limit)
    params = {
        "search_string": query,
        **pagination,
    }
    return _zbmath_get("/v1/author/_search", params)


@mcp.tool
def get_author(author_code: str) -> Dict[str, Any]:
    """
    Get author metadata by zbMATH author code.

    Wraps GET /v1/author/{code}.

    The author code has the form "lastname.firstname-additionalname", e.g.:
      - "huh.june"
      - "bourbaki.nicolas"
    """
    code = author_code.strip()
    if not code:
        raise ValueError("author_code must be non-empty")

    path = f"/v1/author/{parse.quote(code)}"
    return _zbmath_get(path)


# ----------------------------- MSC classification --------------------------


@mcp.tool
def search_msc(query: str, page: int = 0, limit: int = 25) -> Dict[str, Any]:
    """
    Search MSC 2020 classification codes and metadata.

    Wraps GET /v1/classification/_search.

    The `query` uses zbMATH classification syntax, where fields include:
      - any: (default, searches code and text)
      - lv: MSC level (0, 1, 2)
      - cc: MSC code
      - ct: description text

    Example queries:
      - "Geometry"
      - "cc:20J05"
      - "lv:0 cc:20"

    Returns the raw JSON `ResultSearch` payload from zbMATH.
    """
    if not query.strip():
        raise ValueError("query must be a non-empty string")

    pagination = _normalize_pagination(page, limit)
    params = {
        "search_string": query,
        **pagination,
    }
    return _zbmath_get("/v1/classification/_search", params)


@mcp.tool
def get_msc(msc_code: str) -> Dict[str, Any]:
    """
    Get detailed information for a single MSC 2020 code.

    Wraps GET /v1/classification/{code}.

    Example:
      - "20J05" -> Homological methods in group theory
    """
    code = msc_code.strip()
    if not code:
        raise ValueError("msc_code must be non-empty")

    path = f"/v1/classification/{parse.quote(code)}"
    return _zbmath_get(path)


# ----------------------------- Software ------------------------------------


@mcp.tool
def search_software(query: str, page: int = 0, limit: int = 25) -> Dict[str, Any]:
    """
    Search mathematical software records referenced by zbMATH.

    Wraps GET /v1/software/_search with:
      - search_string = query
      - page, results_per_page

    The syntax search supports fields such as:
      - any: (default: includes description, keywords, name, authors)
      - sw: software name
      - au: software author
      - ut: keywords
      - cc: main MSC fields
      - pl: programming language

    Example queries:
      - "sw:Sage*"
      - "ab:geometry & ut:ORMS"
      - "pl:Python & cc:14"
    """
    if not query.strip():
        raise ValueError("query must be a non-empty string")

    pagination = _normalize_pagination(page, limit)
    params = {
        "search_string": query,
        **pagination,
    }
    return _zbmath_get("/v1/software/_search", params)


@mcp.tool
def get_software(software_id: str) -> Dict[str, Any]:
    """
    Get a single software entry by zbMATH / swMATH ID.

    Wraps GET /v1/software/{id}.

    Example:
      - "320" -> GAP
    """
    software_id = software_id.strip()
    if not software_id:
        raise ValueError("software_id must be non-empty")

    path = f"/v1/software/{parse.quote(software_id)}"
    return _zbmath_get(path)


# ---------------------------------------------------------------------------
# Entry point / transport selection
# ---------------------------------------------------------------------------


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="MCP server for the zbMATH Open API (using FastMCP)."
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help=(
            "Run using Streamable HTTP transport instead of stdio. "
            "When set, the server listens on --host/--port and exposes /mcp/."
        ),
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for HTTP transport (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Bind port for HTTP transport (default: 8000).",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    if args.http:
        # Streamable HTTP transport as per FastMCP docs.
        mcp.run(transport="http", host=args.host, port=args.port)
    else:
        # Default stdio transport (for typical MCP clients).
        mcp.run()


if __name__ == "__main__":
    main()
