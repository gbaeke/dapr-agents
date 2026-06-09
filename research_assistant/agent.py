"""A DURABLE research-assistant agent.

`DurableAgent` runs on Dapr Workflows: every LLM turn and tool result is
checkpointed to the `agent-workflow` state store. If this process is killed
mid-task and restarted, the workflow resumes from the last checkpoint instead
of starting over — that is the whole point of the demo.

Run it with the Dapr CLI (see README), not `python agent.py` directly, because
it needs the daprd sidecar + components.
"""

from dotenv import load_dotenv

from dapr_agents import AgentRunner, DurableAgent
from dapr_agents.agents.configs import (
    AgentMemoryConfig,
    AgentRegistryConfig,
    AgentStateConfig,
)
from dapr_agents.hooks import Hooks, HookContext
from dapr_agents.llm import DaprChatClient
from dapr_agents.memory import ConversationDaprStateMemory
from dapr_agents.storage.daprstores.stateservice import StateStoreService

from progress import notify
from tools import fetch_source, web_search

# Agent-to-agent via the shared REGISTRY (auto-discovery) — see the `registry=`
# config below. Instead of hard-wiring `agent_to_tool(..., target_app_id="docs-agent")`,
# both agents register themselves in the `agentregistrystore` under the same team.
# At the start of each run, this agent's `load_tools` activity reads the registry
# and auto-registers every peer (here: InternalDocsAgent) as a callable tool.
# When the LLM calls it, the framework schedules the child workflow
# `dapr.agents.InternalDocsAgent.workflow` on the `docs-agent` app — the same
# durable, cross-sidecar A2A hop, but with zero explicit wiring on this side.
TEAM_NAME = "research-team"  # MUST be identical in docs_agent.py


def _before_llm(ctx: HookContext) -> None:
    """Narrate the reasoning step. Fires inside the call_llm activity (safe for
    I/O — runs once per real execution, not on every workflow replay).

    Returning None means 'Proceed' — we don't alter the call, just report it.
    """
    notify("🧠 Thinking about the next step…")

# Loads OPENAI_API_KEY etc. into this process. The daprd sidecar reads the key
# via envRef, so the key must also be exported in the shell that runs `dapr run`
# (the README shows `set -a; source .env; set +a`).
load_dotenv()


def build_agent() -> DurableAgent:
    return DurableAgent(
        name="ResearchAgent",
        role="Research Assistant",
        instructions=[
            "You research a question using the available tools and write a short, clear answer.",
            "For public/general facts, call web_search first, then fetch_source on the most relevant result(s).",
            "For company-specific facts (internal standards, security policy, approved tools, "
            "on-call procedures), delegate to the InternalDocsAgent tool — it searches the internal wiki.",
            "Many questions need BOTH: web for the general answer, InternalDocsAgent for how the company does it.",
            "Cite the sources you used (https:// for web, doc:// for internal). Keep the final answer to a few sentences.",
            "Before you finalize, draft your answer WITH its citations and send that draft to the "
            "FactCheckAgent tool to verify each claim against its sources.",
            "If the FactCheckAgent returns 'VERDICT: REVISE', fix the flagged claims (drop or "
            "correct unsupported/contradicted statements) and only then give your final answer. "
            "If it returns 'VERDICT: PASS', finalize as-is.",
        ],
        # Only this agent's OWN tools are listed. The InternalDocsAgent is NOT
        # here — it is discovered from the registry at workflow start (see below).
        tools=[web_search, fetch_source],
        # LLM is resolved from the Dapr Conversation component, not hard-coded here.
        llm=DaprChatClient(component_name="llm-provider"),
        # Long-term conversation memory.
        memory=AgentMemoryConfig(
            store=ConversationDaprStateMemory(store_name="agent-memory"),
        ),
        # Durable execution state — this is what survives a crash.
        state=AgentStateConfig(
            store=StateStoreService(store_name="agent-workflow"),
        ),
        # Team registry: register this agent and auto-discover peers as tools.
        # Shared store + identical team_name is what links the two agents.
        registry=AgentRegistryConfig(
            store=StateStoreService(store_name="agentregistrystore"),
            team_name=TEAM_NAME,
        ),
        # Lifecycle hooks: narrate the LLM reasoning step to the progress feed.
        hooks=Hooks(before_llm_call=[_before_llm]),
    )


def main() -> None:
    agent = build_agent()
    runner = AgentRunner()
    try:
        # Expose the agent over HTTP on :8001 and start the workflow runtime.
        runner.serve(agent, port=8001)
    finally:
        runner.shutdown()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted. (Durable state is preserved — restart to resume.)")
