# Durable Research Assistant — a Dapr Agents demo

A minimal but complete **durable agent** built with [Dapr Agents](https://docs.dapr.io/developing-ai/dapr-agents/).
The point of the demo: a `DurableAgent` runs on top of **Dapr Workflows**, so every
step of its tool-calling loop is checkpointed to a state store. **Kill the process
mid-task, restart it, and the same workflow resumes and finishes** — no lost work.

## What's distinctive here (vs. a plain LLM SDK)

- **Durability** — the agent's execution is persisted to Redis. Crashes are survivable.
- **LLM-as-a-component** — the model is configured in `resources/llm-provider.yaml`, not
  in Python. Swap OpenAI → Azure OpenAI → Ollama by editing YAML, no code change.
- **Tool calling** — plain Python functions decorated with `@tool`.
- **State you can inspect** — workflow + conversation state live in Redis.

## Project layout

```
research_assistant/
├── agent.py            # ResearchAgent (web search) + AgentRunner().serve(port=8001)
├── tools.py            # @tool web_search + fetch_source — real Tavily
├── docs_agent.py       # InternalDocsAgent (callee in the A2A demo), serve(port=8002)
├── docs_tools.py       # @tool internal_docs_search + fetch_internal_doc — MOCKED internal wiki
├── trigger.py          # Python HTTP client: submit a task, poll the durable workflow to completion
├── dapr.yaml           # `dapr run -f .` multi-app run file (research-agent + docs-agent)
├── resources/
│   ├── llm-provider.yaml     # conversation.openai → gpt-4o-mini, key via envRef OPENAI_API_KEY
│   ├── agent-workflow.yaml   # Redis state store, actorStateStore=true → DURABLE execution state
│   └── agent-memory.yaml     # Redis state store → conversation history
├── .env                # OPENAI_API_KEY=... + TAVILY_API_KEY=... (gitignored — never commit)
└── pyproject.toml      # pinned to Python 3.11–3.13 (dapr-agents does not support 3.14)
```

Both apps share the three `resources/` components — Dapr namespaces workflow/actor
state by appID, so the two agents don't collide.

## Prerequisites

- **Docker** running.
- **Dapr CLI** + initialized runtime: `dapr init` (provisions Redis, placement, scheduler,
  and Zipkin as containers). Verify with `docker ps | grep dapr`.
- **uv** (Python package manager). The project pins Python **3.13** via `.python-version`
  because dapr-agents requires `>=3.11,<3.14`.
- An **OpenAI API key**.

## Setup

```bash
cd research_assistant
cp .env.example .env          # then put your real key in .env
uv sync                       # installs dapr-agents into .venv (Python 3.13)
```

## Run

The OpenAI key is read by the daprd **sidecar** via `envRef`, so it must be exported in the
shell that launches `dapr run`. Source `.env` first:

```bash
set -a; source .env; set +a
dapr run -f .
```

You should see `Workflow engine started` and `dapr initialized. Status: Running`, and the
app listening on `:8001`.

## Invoke it

**Via HTTP (curl).** Submitting returns an `instance_id` immediately — the work runs as a
durable workflow in the background:

```bash
curl -s -X POST http://localhost:8001/agent/run \
  -H 'Content-Type: application/json' \
  -d '{"task":"What is Dapr Agents and what makes a durable agent durable?"}'
# → {"instance_id":"...","status_url":"/agent/instances/..."}

curl -s http://localhost:8001/agent/instances/<instance_id>   # poll until runtime_status=COMPLETED
```

**Via the Python client** (submit + poll to completion, no extra sidecar needed):

```bash
uv run python trigger.py "What is a durable agent in Dapr?"
```

> Note: dapr-agents 1.0.3 also ships a `trigger_agent()` helper that calls the Workflow API
> directly, but it has a bug in that release (`DaprWorkflowClient` context-manager), so this
> demo uses the stable HTTP path. Swap it back once you upgrade to a version where it's fixed.

## ⭐ The durability walkthrough (the whole point)

1. Start the agent: `dapr run -f .`
2. Submit a task (curl above). Note the `instance_id`. The agent enters the **deliberately
   slow** `web_search` tool (`asyncio.sleep(8)` in `tools.py`) — your window to crash it.
3. **Crash it** within those 8 seconds — `Ctrl-C` the `dapr run`, or from another terminal:
   ```bash
   pkill -9 -f agent.py
   ```
4. **Restart**: `set -a; source .env; set +a; dapr run -f .`
5. Poll the **same** `instance_id`:
   ```bash
   curl -s http://localhost:8001/agent/instances/<instance_id>
   ```
   It transitions `RUNNING → COMPLETED` and returns the finished, cited answer. Same instance,
   resumed from its last checkpoint — not restarted from scratch.

A non-durable agent would simply lose the in-flight task. That contrast is the lesson.

## 🤝 Agent-to-agent (A2A): how the two agents talk

Dapr Agents has two A2A models. This demo uses the **direct / "agent-as-tool"** one
(the other is event-driven pub/sub + an orchestrator — see Stretch goals).

**The wiring** (`agent.py`):

```python
from dapr_agents.tool.workflow import agent_to_tool

internal_docs_agent = agent_to_tool(
    "InternalDocsAgent",
    "Consult the company's INTERNAL documentation …",
    target_app_id="docs-agent",      # the other Dapr app
)
# …then just add it to the ResearchAgent's tools=[…] list.
```

**What actually happens** when the ResearchAgent's LLM decides to use it:

```
ResearchAgent workflow (app: research-agent, :8001)
        │  yield ctx.call_child_workflow(
        │      workflow="dapr.agents.InternalDocsAgent.workflow",
        │      input={"task": "<the question>"},
        │      app_id="docs-agent")
        ▼
InternalDocsAgent workflow (app: docs-agent, :8002)   ← its OWN durable run
        │  internal_docs_search → fetch_internal_doc
        ▼
   final answer ──────────────────────────────────────▶ returned as the tool result
```

So **one agent's durable workflow becomes a checkpointed step inside another's** —
across two `daprd` sidecars, no hand-written HTTP, and durable end-to-end (crash
either side and replay resumes). The target is found by `app_id`; an alternative is
a shared `AgentRegistryConfig(team_name=…)` for auto-discovery by name.

**Try it** — ask something that needs *both* the public web and the internal wiki:

```bash
uv run python trigger.py "What is a Dapr state store, and which one are we required to use in production?"
```

Watch the live feed: you'll see the ResearchAgent's `🔍 Searching the web…` lines
*and* the delegated `🏢 [InternalDocs] Searching internal wiki…` lines interleaved —
the second agent narrating from inside the first agent's run. The final answer cites
both `https://` (web) and `doc://` (internal) sources.

> The internal corpus is mocked in `docs_tools.py` (offline, deterministic) so the A2A
> hop is the lesson, not retrieval quality. Same swap-in seam as `tools.py`.

## Inspect the persisted state

The workflow and conversation state live in the Dapr Redis container:

```bash
docker exec dapr_redis redis-cli KEYS '*'        # see the workflow + actor + memory keys
```

## Make it real (swap-in seam)

`tools.py` uses mock, deterministic tools so the durability demo is reproducible offline.
To make it a real research agent, replace the bodies of `web_search` / `fetch_source` with a
real search API (Tavily, Bing, DuckDuckGo) and an HTTP fetch — the `@tool` signatures and the
agent stay identical.

## Stretch goals

- **Tracing:** `dapr init` already started Zipkin at <http://localhost:9411>. Send a task,
  then open Zipkin to see the agent's LLM + tool steps — and the *resumed* run stitched into a
  single trace.
- **Swap the LLM provider:** edit `resources/llm-provider.yaml` (e.g. `conversation.azure.openai`
  or an Ollama endpoint). No Python changes.
- **Event-driven multi-agent (the *other* A2A model):** instead of agent-as-tool, give each
  agent an `AgentPubSubConfig` (agent topic + shared broadcast topic) and run an **orchestrator**
  (`execution.orchestration_mode = ROUNDROBIN | RANDOM | AGENT`) that passes turns over Dapr
  pub/sub. That's a *team of peers* rather than caller→callee delegation. See Dapr's
  `04-multi-agent-workflows` "Fellowship" example.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `requires-python` / install fails | You're on Python 3.14. The project pins 3.13 via `.python-version`; run through `uv`. |
| Empty/401 from OpenAI | Key not exported to the sidecar. Run `set -a; source .env; set +a` before `dapr run`. |
| `connection refused` to Redis | `dapr init` hasn't run, or Docker is down. Check `docker ps | grep dapr_redis`. |
| Port 6379 already allocated on `dapr init` | Another Redis is bound to 6379. Stop it, then `dapr uninstall --all && dapr init`. |
| Port 8001/8002 in use after a hard Ctrl-C | A `uv`-spawned child was orphaned. `pkill -f agent.py; pkill -f docs_agent.py`. |
| `OrchestratorNotRegisteredError` / child workflow not found | The `docs-agent` app isn't up, or its appID ≠ `target_app_id` in `agent.py`. Start both with `dapr run -f .`. |
