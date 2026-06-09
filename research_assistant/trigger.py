"""HTTP client for the durable research agent, with a run ledger.

Because the durable agent returns a server-generated instance_id (you can't
choose it) and there's no "list all runs" API, the client is responsible for
remembering what it launched. This script writes every run to a local ledger
(runs.jsonl) the moment it's submitted — before polling — so the ID survives
even if this client crashes. You can then come back later and check results.

Usage:
    uv run python trigger.py "your question"     # submit + live progress, record to ledger
    uv run python trigger.py --list              # list past runs + their current status
    uv run python trigger.py --check <instance_id>   # show one run's status/answer

No Dapr sidecar needed — this is a plain HTTP client.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone

import requests

import progress

BASE = "http://localhost:8001"
LEDGER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs.jsonl")


# --- ledger helpers -------------------------------------------------------

def record_run(instance_id: str, question: str) -> None:
    """Append a run to the ledger immediately, so it survives a client crash."""
    entry = {
        "instance_id": instance_id,
        "question": question,
        "submitted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with open(LEDGER, "a") as f:
        f.write(json.dumps(entry) + "\n")


def load_ledger() -> list[dict]:
    if not os.path.exists(LEDGER):
        return []
    with open(LEDGER) as f:
        return [json.loads(line) for line in f if line.strip()]


def find_question(instance_id: str) -> str:
    for e in load_ledger():
        if e["instance_id"] == instance_id:
            return e["question"]
    return "(not in ledger)"


# --- server queries -------------------------------------------------------

def get_status(instance_id: str) -> dict:
    return requests.get(f"{BASE}/agent/instances/{instance_id}", timeout=10).json()


def answer_of(info: dict) -> str:
    raw = info.get("serialized_output")
    if not raw:
        return ""
    try:
        return json.loads(raw).get("content", "")
    except Exception:
        return raw


# --- commands -------------------------------------------------------------

def submit(question: str) -> None:
    progress.reset()
    started = requests.post(f"{BASE}/agent/run", json={"task": question}, timeout=30).json()
    instance_id = started["instance_id"]
    record_run(instance_id, question)  # persist BEFORE polling
    print(f"Submitted. instance_id={instance_id}  (recorded in runs.jsonl)\n--- live progress ---")

    info: dict = {}
    while True:
        for line in progress.drain():
            print(f"  {line}")
        info = get_status(instance_id)
        if info.get("runtime_status") in ("COMPLETED", "FAILED", "TERMINATED"):
            break
        time.sleep(1)
    for line in progress.drain():
        print(f"  {line}")

    print("---------------------")
    if info.get("runtime_status") == "COMPLETED":
        print(f"\n=== Answer ===\n{answer_of(info)}")
    else:
        print(f"\nWorkflow ended with status: {info.get('runtime_status')}")
    print(f"\n(Check again later: uv run python trigger.py --check {instance_id})")


def list_runs() -> None:
    runs = load_ledger()
    if not runs:
        print("No runs recorded yet (runs.jsonl is empty).")
        return
    print(f"{'SUBMITTED':20}  {'STATUS':12}  {'INSTANCE_ID':34}  QUESTION")
    for e in runs:
        try:
            status = get_status(e["instance_id"]).get("runtime_status", "?")
        except Exception:
            status = "UNREACHABLE"
        q = e["question"][:50]
        print(f"{e['submitted_at']:20}  {status:12}  {e['instance_id']:34}  {q}")


def check(instance_id: str) -> None:
    try:
        info = get_status(instance_id)
    except Exception as exc:
        print(f"Could not reach the agent: {exc}")
        return
    status = info.get("runtime_status", "UNKNOWN")
    print(f"instance_id : {instance_id}")
    print(f"question    : {find_question(instance_id)}")
    print(f"status      : {status}")
    if status == "COMPLETED":
        print(f"\n=== Answer ===\n{answer_of(info)}")
    elif status in ("RUNNING", "PENDING"):
        print("\nStill running — check again shortly.")
    else:
        print(f"\nNo answer available (status {status}).")


def main() -> None:
    args = sys.argv[1:]
    if not args:
        submit("What is Dapr Agents and what makes a durable agent durable?")
    elif args[0] == "--list":
        list_runs()
    elif args[0] == "--check":
        if len(args) < 2:
            print("usage: trigger.py --check <instance_id>")
            return
        check(args[1])
    else:
        submit(" ".join(args))


if __name__ == "__main__":
    main()
