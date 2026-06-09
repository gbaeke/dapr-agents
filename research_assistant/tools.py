"""Tools for the research assistant — backed by the Tavily web search API.

`web_search` runs a real Tavily search; `fetch_source` pulls the full page text
via Tavily's extract endpoint. Both emit progress lines (see progress.py) so the
client can narrate what's happening.

Optional demo knobs (env vars):
- FAIL_RATE (0..1): randomly raise in web_search to demo the LLM-driven retry
  loop (the run_tool activity catches the error and hands it back to the LLM).
- SEARCH_DELAY_SECONDS: artificial delay before the search returns — handy as the
  "crash window" for the durability demo (kill the process mid-search).
"""

import asyncio
import os
import random

from dapr_agents import tool
from tavily import AsyncTavilyClient

from progress import notify

# Cap extracted page text so a single source can't blow up conversation/state size.
_MAX_EXTRACT_CHARS = 4000


def _client() -> AsyncTavilyClient:
    """Build a Tavily client from TAVILY_API_KEY (loaded from .env by agent.py)."""
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        raise RuntimeError("TAVILY_API_KEY is not set — add it to .env.")
    return AsyncTavilyClient(api_key=key)


@tool
async def web_search(query: str) -> str:
    """Search the web for sources about a query. Returns ranked title/url/snippet results.

    Args:
        query: What to search for.
    """
    notify(f"🔍 Searching the web for: {query!r}")

    # Demo only: inject random failures to observe the agent's (LLM-driven) retry loop.
    fail_rate = float(os.getenv("FAIL_RATE", "0"))
    if fail_rate and random.random() < fail_rate:
        notify("⚠️ Search hit a transient error — the agent will retry")
        raise RuntimeError(f"Simulated transient search failure (FAIL_RATE={fail_rate})")

    # Optional artificial delay = the crash window for the durability demo.
    delay = float(os.getenv("SEARCH_DELAY_SECONDS", "0"))
    if delay:
        await asyncio.sleep(delay)

    response = await _client().search(query, max_results=5)
    results = response.get("results", [])
    notify(f"✅ Found {len(results)} source(s)")
    if not results:
        return "No results found."

    lines = [
        f"- {r.get('title') or '(untitled)'} ({r.get('url')}): {(r.get('content') or '').strip()}"
        for r in results
    ]
    return "Search results:\n" + "\n".join(lines)


@tool
async def fetch_source(url: str) -> str:
    """Fetch the full text of a source by URL so it can be summarized and cited.

    Args:
        url: A URL returned by web_search.
    """
    notify(f"📄 Reading source: {url}")
    response = await _client().extract(urls=[url])
    results = response.get("results", [])
    if not results:
        return f"Could not extract content from {url}."

    raw = (results[0].get("raw_content") or "").strip()
    if not raw:
        return f"No extractable content at {url}."
    return raw[:_MAX_EXTRACT_CHARS]
