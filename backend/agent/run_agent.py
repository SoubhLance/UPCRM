"""
Run the win-back agent in the terminal.

Run from any folder:  python backend/agent/run_agent.py
"""
import sys
from pathlib import Path

# Lets "agent" and "ml" be imported from any folder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.graph import build_graph  # noqa: E402

EMPTY_STATE = {"customers": [], "drafts": [], "problems": [], "decisions": [], "results": []}


def show_rejected(state, problems):
    """Print what check rejected, before a redraft replaces it."""
    found = {p["customer_id"]: p["problems"] for p in problems}
    for d in state["drafts"]:
        if d["customer_id"] in found:
            print(f"\n--- REJECTED: customer {d['customer_id']}, attempt {d['attempts']}, "
                  f"{d['provider'] or d['source']} ---")
            for problem in found[d["customer_id"]]:
                print(f"  problem: {problem}")
            print(f"Subject: {d['subject']}\n\n{d['body']}\n")


def show_drafts(state):
    customers = {c["customer_id"]: c for c in state["customers"]}
    problems = {p["customer_id"]: p["problems"] for p in state["problems"]}
    for number, d in enumerate(state["drafts"], start=1):
        c = customers[d["customer_id"]]
        print(f"\n=== Draft {number}: customer {c['customer_id']}, {c['buyer_type']}, "
              f"{c['orders']} order(s), {c['days_quiet']} days quiet ===")
        print(f"Written by: {d['source']} {d['provider']}, attempt {d['attempts']}")
        print(f"Check: {'; '.join(problems.get(c['customer_id'], ['OK']))}")
        print(f"Subject: {d['subject']}\n\n{d['body']}")


def main():
    sys.stdout.reconfigure(errors="replace")  # an emoji must not crash an old terminal
    state = EMPTY_STATE
    # "updates" shows what each node returned, "values" shows the full state after it
    for mode, data in build_graph().stream(state, stream_mode=["updates", "values"]):
        if mode == "values":
            state = data
            continue
        for node, changes in data.items():
            print(f"Node '{node}' returned:", ", ".join(f"{len(v)} {k}" for k, v in changes.items()))
            if node == "check":
                show_rejected(state, changes["problems"])
    show_drafts(state)


if __name__ == "__main__":
    main()
