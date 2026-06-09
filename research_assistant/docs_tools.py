"""Tools for the internal-docs agent — a MOCKED internal knowledge base.

Unlike tools.py (real Tavily web search), this is deliberately fake: a small
in-memory corpus of "company internal" documents with a naive keyword search.
The point of the demo is the *agent-to-agent* hop, not the retrieval quality —
so the corpus is offline and deterministic.

Swap-in seam: replace `_CORPUS` + the search body with a real internal source
(Confluence, SharePoint, a vector store, an internal RAG endpoint). The `@tool`
signatures and the agent stay identical — same lesson as tools.py.

Internal sources use a `doc://` URL scheme so an answer can cite them and you can
tell them apart from the public `https://` URLs the web-search agent returns.
"""

from dapr_agents import tool

from progress import notify

# A tiny, fake "internal wiki". Each entry is one internal document.
# Keep the bodies short — they go straight into the agent's conversation/state.
_CORPUS: list[dict] = [
    {
        "id": "doc://eng/agent-platform-standards",
        "title": "Agent Platform Standards",
        "tags": ["agent", "dapr", "platform", "standards", "durable", "workflow"],
        "body": (
            "All production agents MUST be built as Dapr DurableAgents so that in-flight "
            "work survives deploys and crashes. Interactive chat surfaces are the only "
            "exception. Every agent is its own Dapr app with a dedicated appID. Agent-to-agent "
            "calls go through agent_to_tool / call_agent (durable child workflows), never raw HTTP."
        ),
    },
    {
        "id": "doc://eng/state-store-policy",
        "title": "State Store Policy (Prod vs Dev)",
        "tags": ["state", "redis", "postgres", "postgresql", "store", "database", "prod"],
        "body": (
            "Local dev uses the Redis state store provisioned by `dapr init`. PRODUCTION "
            "agents MUST use the managed PostgreSQL cluster: state.postgresql v2 with "
            "actorStateStore: \"true\" for the workflow store. Give every component its own "
            "tableName. Never point a prod agent at the shared dev Redis."
        ),
    },
    {
        "id": "doc://security/secrets-and-keys",
        "title": "Secrets & API Key Handling",
        "tags": ["security", "secrets", "api", "key", "openai", "rotation", "env"],
        "body": (
            "LLM provider keys are stored in the platform secret store and injected into the "
            "daprd sidecar via a secretKeyRef — NOT a plaintext .env in prod. Keys are rotated "
            "every 90 days. Any key that appears in a log, ticket, or chat is considered leaked "
            "and must be rotated within 24 hours."
        ),
    },
    {
        "id": "doc://eng/llm-provider-policy",
        "title": "Approved LLM Providers",
        "tags": ["llm", "model", "provider", "openai", "azure", "anthropic", "gpt", "policy"],
        "body": (
            "Default model for background agents is gpt-4o-mini via the Dapr Conversation "
            "component (conversation.openai). Azure OpenAI is approved for regulated workloads. "
            "Self-hosted Ollama is dev-only. The provider is chosen in component YAML, so swapping "
            "it requires no code change and a platform-team review of the new endpoint."
        ),
    },
    {
        "id": "doc://ops/oncall-and-incidents",
        "title": "On-call & Incident Response",
        "tags": ["oncall", "on-call", "incident", "ops", "runbook", "pager", "sev"],
        "body": (
            "A stuck or failed agent workflow is a Sev-3 unless it blocks customer orders, then "
            "Sev-2. First responder inspects the run in the Diagrid Dashboard (workflow instance "
            "history), then terminates or purges the instance via the agent's HTTP routes. "
            "Durable replay means most transient failures self-heal on sidecar restart."
        ),
    },
]


@tool
async def internal_docs_search(query: str) -> str:
    """Search the company's INTERNAL documentation (wiki, runbooks, policies).

    Use this for company-specific facts that are not on the public web: internal
    standards, security policy, approved tools, on-call procedures.

    Args:
        query: What to look for in the internal docs.
    """
    notify(f"🏢 [InternalDocs] Searching internal wiki for: {query!r}")

    terms = {t for t in query.lower().replace("?", " ").split() if len(t) > 2}

    # Naive scoring: count term hits across tags + title + body.
    scored: list[tuple[int, dict]] = []
    for doc in _CORPUS:
        haystack = " ".join([doc["title"], " ".join(doc["tags"]), doc["body"]]).lower()
        score = sum(haystack.count(term) for term in terms)
        if score:
            scored.append((score, doc))

    scored.sort(key=lambda s: s[0], reverse=True)
    hits = [doc for _, doc in scored[:3]]
    notify(f"✅ [InternalDocs] Matched {len(hits)} internal doc(s)")

    if not hits:
        return "No matching internal documents found."

    lines = [f"- {d['title']} ({d['id']}): {d['body']}" for d in hits]
    return "Internal documents:\n" + "\n".join(lines)


@tool
async def fetch_internal_doc(doc_id: str) -> str:
    """Fetch the full text of one internal document by its doc:// id.

    Args:
        doc_id: A doc:// id returned by internal_docs_search.
    """
    notify(f"📄 [InternalDocs] Opening {doc_id}")
    for doc in _CORPUS:
        if doc["id"] == doc_id:
            return f"{doc['title']}\n\n{doc['body']}"
    return f"No internal document with id {doc_id}."
