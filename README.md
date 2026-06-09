# dapr-agents

A hands-on exploration of [Dapr Agents](https://docs.dapr.io/developing-ai/dapr-agents/) — building **durable**, multi-agent systems on Dapr Workflows.

## Contents

- **[`research_assistant/`](research_assistant/)** — a durable multi-agent demo:
  - **ResearchAgent** (`:8001`) — researches a question with web search, then drafts an answer.
  - **InternalDocsAgent** (`:8002`) — answers from a mocked internal wiki.
  - **FactCheckAgent** (`:8003`) — independently verifies the draft against its cited sources before it's finalized.

  The three agents collaborate via a **shared agent registry** (auto-discovery by `team_name`) rather than hard-wired addresses, and every run is a durable, replayable Dapr Workflow. See [`research_assistant/README.md`](research_assistant/README.md) for how to run it.

- **[`docs/learnings.html`](docs/learnings.html)** — a self-contained write-up of everything learned building this: durability & replay, Dapr vs LLM-driven retries, agent-to-agent communication, and multi-agent with the agent registry (incl. the `keyPrefix: none` gotcha).

## Running it

Requires the Dapr CLI (`dapr init`), `uv`, and an OpenAI + Tavily API key. Copy `research_assistant/.env.example` to `.env`, fill in your keys, then:

```bash
cd research_assistant
set -a; source .env; set +a   # daprd reads keys via envRef
dapr run -f .
```

> **Note:** `.env` is gitignored — never commit real keys.
