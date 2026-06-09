# Dapr Agents — Durable Research Assistant Demo

**Date:** 2026-06-08
**Goal:** Learn Dapr Agents by building a single **durable agent** that demonstrates the
framework's distinctive value: a tool-calling agent whose execution is checkpointed to a
state store, so it **survives a process crash and resumes** mid-task. LLM backend is OpenAI,
run locally on macOS with Docker.

## Why this demo

Dapr Agents' headline differentiator over a plain LLM SDK is **durability**: a `DurableAgent`
runs on top of Dapr Workflows, so each step of its tool-calling loop is persisted. We make
this visible by giving the agent a deliberately slow tool, killing the process while that tool
runs, restarting it, and watching the workflow resume from persisted state instead of starting
over.

Secondary learning moments:
- **LLM-as-a-component** — the model is configured in a Dapr Conversation component (YAML),
  not in Python. Swapping providers needs no code change.
- **Tool calling** via the `@tool` decorator.
- **State inspection** — peek at workflow + conversation state in Redis.

## Scope

In scope (Approach A):
- One `DurableAgent` ("ResearchAgent") with mock/offline tools.
- HTTP invocation (`AgentRunner().serve(...)`) as the primary path.
- Programmatic invocation (`trigger_agent(...)`) as a second path.
- The crash-and-resume durability walkthrough, documented in the README.

Out of scope (explicitly):
- Real web search / live HTTP fetching — tools are mock + deterministic so the durability demo
  is reproducible. A clearly-marked seam is left to swap in real tools later.
- Multi-agent orchestration / agents-as-tools (the user asked to focus on a durable agent).
- Kubernetes deployment.
- Zipkin tracing — documented as an **optional stretch** in the README, not built into the
  core demo.

## Environment notes

- dapr-agents requires **Python 3.11–3.13**; this machine has 3.14. The project is pinned to
  **3.13** via `uv` (`uv python pin 3.13` / `.python-version`), so the system Python is untouched.
- `dapr init` provisions Redis + the placement/scheduler services in Docker. Redis backs both
  state stores.
- OpenAI key supplied via `.env` (`OPENAI_API_KEY`) and referenced from the component YAML.

## Architecture

```
  curl / trigger.py                AgentRunner (HTTP :8001)
        │                                   │
        ▼                                   ▼
   ResearchAgent  ──tool calls──►  tools.py (web_search [slow], summarize_source)
   (DurableAgent)
        │  execution state                │  conversation history
        ▼                                  ▼
   agent-workflow (Redis,            agent-memory (Redis)
   actorStateStore=true)
        │
        ▼
   llm-provider  (Dapr Conversation component → OpenAI gpt-4o-mini)
```

## Components / files

```
research_assistant/
├── agent.py            # DurableAgent definition + AgentRunner().serve(port=8001)
├── tools.py            # @tool web_search (slow), summarize_source — mock/deterministic
├── trigger.py          # trigger_agent("ResearchAgent", input={...}) — second invocation path
├── dapr.yaml           # multi-app run file; points at ./resources
├── pyproject.toml      # deps: dapr-agents, python-dotenv; requires-python <3.14
├── .python-version     # 3.13
├── .env.example        # OPENAI_API_KEY=
├── resources/
│   ├── llm-provider.yaml     # conversation.openai, key from OPENAI_API_KEY, model gpt-4o-mini
│   ├── agent-workflow.yaml   # state.redis, actorStateStore=true (execution state)
│   └── agent-memory.yaml     # state.redis (conversation history)
└── README.md           # setup, run, durability walkthrough, state inspection, stretch goals
```

### Key API shapes (verified against dapr/dapr-agents `main`)

- `DurableAgent(name=, role=, instructions=[...], tools=[...], llm=DaprChatClient(component_name="llm-provider"), memory=AgentMemoryConfig(store=ConversationDaprStateMemory(store_name="agent-memory")), state=AgentStateConfig(store=StateStoreService(store_name="agent-workflow")))`
- Tools: `from dapr_agents import tool`; `@tool async def web_search(query: str) -> str: ...`
- Serve: `runner = AgentRunner(); runner.serve(agent, port=8001)`
- Trigger: `from dapr_agents import trigger_agent; trigger_agent("ResearchAgent", input={"task": "..."}, app_id="research-agent")`

## Data flow

1. A research question arrives via HTTP POST (or `trigger.py`).
2. ResearchAgent (a durable workflow) plans, calls `web_search` (slow), then `summarize_source`.
3. Each LLM turn and tool result is checkpointed to `agent-workflow` (Redis); conversation
   history goes to `agent-memory`.
4. Agent composes a short, cited answer and returns it.

## The durability walkthrough (the point of the demo)

1. Start: `dapr run -f dapr.yaml`.
2. Send a question; agent enters the slow `web_search` tool (a few seconds' sleep).
3. **Kill** the agent process (Ctrl-C / kill) while it's in the slow tool.
4. **Restart** with the same `dapr run`.
5. Observe: the workflow **resumes** from the last checkpoint rather than re-running completed
   steps, and returns the final answer. Compare against a non-durable agent's behavior (lost
   work) to make the contrast explicit in the README.
6. Optionally inspect Redis keys to see persisted workflow + memory state.

## Error handling

- Missing `OPENAI_API_KEY` → README troubleshooting + fail-fast note.
- Python 3.14 default → `.python-version` pin + README note.
- Redis not running → reminder to run `dapr init` and that Docker must be up.
- Tools are mock, so no network failure modes in the core demo.

## Testing / verification

- Happy path: question in → cited answer out.
- Durability: kill-and-resume produces a completed result without redoing finished tool calls.
- Both invocation paths (HTTP + `trigger_agent`) return a result.

## Stretch goals (documented, not built)

- Swap mock tools for a real search/fetch behind the existing seam.
- Enable Zipkin and view the resumed run as one continuous distributed trace (quickstart 07).
- Add a second specialized agent exposed as a tool (agents-as-tools).
