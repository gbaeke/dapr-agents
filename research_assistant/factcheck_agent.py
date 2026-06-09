"""The FactCheckAgent — a third DURABLE agent that verifies research answers.

This is the "agent reviewing another agent" peer in the demo. The ResearchAgent
drafts an answer with citations, then delegates to THIS agent before finalizing.
The fact-checker independently re-reads the cited sources — public web pages via
`fetch_source`/`web_search` AND internal `doc://` pages via the same tools the
InternalDocsAgent uses — and judges whether each claim is actually supported.

How the ResearchAgent reaches it (see agent.py):
    All three agents join the same team registry (`registry=` below, shared store +
    team_name). On each run the ResearchAgent's `load_tools` activity reads the
    registry and auto-registers THIS agent as a tool. When the tool is called, the
    ResearchAgent's workflow schedules a CHILD WORKFLOW named
    `dapr.agents.FactCheckAgent.workflow` on the `factcheck-agent` app — a durable,
    cross-sidecar A2A hop, with zero explicit target_app_id wiring on either side.

It deliberately has its OWN retrieval tools rather than trusting the draft: a
fact-checker that only re-read the researcher's summary would rubber-stamp it.

Run it with the Dapr CLI as part of `dapr run -f .` (see dapr.yaml / README),
not `python factcheck_agent.py` directly.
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
from tools import fetch_source, web_search

load_dotenv()

TEAM_NAME = "research-team"  # MUST match agent.py / docs_agent.py


def _before_llm(ctx: HookContext) -> None:
    """Narrate the fact-checker's reasoning into the shared progress feed."""
    notify("🧠 [FactCheck] Re-checking a claim against its source…")


def build_agent() -> DurableAgent:
    return DurableAgent(
        # NAME drives the workflow id the caller targets:
        # dapr.agents.FactCheckAgent.workflow.
        name="FactCheckAgent",
        role="Research Fact-Checker",
        # `goal` is what the ResearchAgent's LLM sees as this tool's description
        # (the registry builds it from role + goal), so make it say WHEN to call.
        goal=(
            "Independently verify a DRAFT research answer against its cited sources before it "
            "is finalized. Given the draft text plus its https:// and doc:// citations, re-read "
            "the sources and judge whether each factual claim is actually supported. Catch "
            "unsupported claims, contradictions, and missing citations."
        ),
        instructions=[
            "You are given a draft answer and its list of citations as the task.",
            "Do NOT trust the draft's summary of a source. Independently RE-READ each cited "
            "source: fetch_source for https:// URLs, fetch_internal_doc for doc:// ids. Use "
            "web_search or internal_docs_search if a claim has no citation and you must check it.",
            "For EACH distinct factual claim, return a verdict: SUPPORTED, UNSUPPORTED "
            "(no source backs it), or CONTRADICTED (a source says otherwise) — with one line "
            "of evidence (quote or doc id).",
            "End with an overall verdict on its own line: 'VERDICT: PASS' if every claim is "
            "supported, otherwise 'VERDICT: REVISE' followed by the specific corrections needed.",
            "Be terse. You are a checker, not a rewriter — do not produce a new answer.",
        ],
        # Its OWN retrieval tools — both web and internal — so it can verify either
        # citation scheme rather than rubber-stamping the researcher's claims.
        tools=[fetch_source, web_search, fetch_internal_doc, internal_docs_search],
        llm=DaprChatClient(component_name="llm-provider"),
        memory=AgentMemoryConfig(
            store=ConversationDaprStateMemory(store_name="agent-memory"),
        ),
        state=AgentStateConfig(
            store=StateStoreService(store_name="agent-workflow"),
        ),
        # Same team registry → ResearchAgent auto-discovers this agent as a tool.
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
        # Distinct port from ResearchAgent (8001) and InternalDocsAgent (8002).
        runner.serve(agent, port=8003)
    finally:
        runner.shutdown()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted. (Durable state is preserved — restart to resume.)")
