"""The InternalDocsAgent — a second DURABLE agent, in its own Dapr app.

This is the *callee* in the agent-to-agent demo. It is an ordinary DurableAgent
(same shape as agent.py's ResearchAgent), but its tools search a MOCKED internal
knowledge base instead of the public web. It runs as a separate Dapr app
(appID `docs-agent`, port 8002) with its own daprd sidecar.

How the ResearchAgent reaches it (see agent.py):
    Both agents join the same team registry (`registry=` below, shared store +
    team_name). On each run the ResearchAgent's `load_tools` activity reads the
    registry and auto-registers THIS agent as a tool. When that tool is called,
    the ResearchAgent's workflow schedules a CHILD WORKFLOW named
    `dapr.agents.InternalDocsAgent.workflow` on the `docs-agent` app — i.e. one
    agent's durable workflow becomes a step inside another's. Cross-sidecar,
    checkpointed end-to-end. No explicit target_app_id wiring on either side.

Run it with the Dapr CLI as part of `dapr run -f .` (see dapr.yaml / README),
not `python docs_agent.py` directly.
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

from docs_tools import fetch_internal_doc, internal_docs_search
from progress import notify

load_dotenv()

TEAM_NAME = "research-team"  # MUST match agent.py


def _before_llm(ctx: HookContext) -> None:
    """Narrate the internal-docs agent's reasoning into the shared progress feed."""
    notify("🧠 [InternalDocs] Thinking about which internal docs to consult…")


def build_agent() -> DurableAgent:
    return DurableAgent(
        # The NAME drives the workflow id the caller targets:
        # dapr.agents.InternalDocsAgent.workflow — keep it in sync with agent.py.
        name="InternalDocsAgent",
        role="Internal Documentation Specialist",
        # `goal` matters now: when a peer discovers this agent via the registry,
        # the tool description it shows its LLM is built from role + goal. Make it
        # describe WHEN to delegate here, the way the old explicit description did.
        goal=(
            "Answer questions from the company's INTERNAL documentation — engineering "
            "standards, security policy, approved tools, and on-call runbooks — that "
            "are not available on the public web."
        ),
        instructions=[
            "You answer questions using ONLY the company's internal documentation.",
            "Always call internal_docs_search first; fetch_internal_doc for the full text if needed.",
            "Cite the doc:// ids you used. If the internal docs don't cover it, say so plainly.",
            "Keep the answer to a few sentences.",
        ],
        tools=[internal_docs_search, fetch_internal_doc],
        llm=DaprChatClient(component_name="llm-provider"),
        # Reuses the same Redis components as the ResearchAgent. That's safe:
        # Dapr namespaces workflow/actor state by appID, so the two agents don't
        # collide even though they share the component definitions.
        memory=AgentMemoryConfig(
            store=ConversationDaprStateMemory(store_name="agent-memory"),
        ),
        state=AgentStateConfig(
            store=StateStoreService(store_name="agent-workflow"),
        ),
        # Join the same team registry so the ResearchAgent can discover this agent
        # (and dispatch to it) without any explicit target_app_id wiring.
        registry=AgentRegistryConfig(
            store=StateStoreService(store_name="agentregistrystore"),
            team_name=TEAM_NAME,
        ),
        hooks=Hooks(before_llm_call=[_before_llm]),
    )


def main() -> None:
    agent = build_agent()
    runner = AgentRunner()
    try:
        # Different port from the ResearchAgent (8001). The appID is set in dapr.yaml.
        runner.serve(agent, port=8002)
    finally:
        runner.shutdown()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted. (Durable state is preserved — restart to resume.)")
