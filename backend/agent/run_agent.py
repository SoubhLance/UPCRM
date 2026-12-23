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


def show_drafts(state):
    customers = {c["customer_id"]: c for c in state["customers"]}
    problems = {p["customer_id"]: p["problems"] for p in state["problems"]}
    for number, d in enumerate(state["drafts"], start=1):
        c = customers[d["customer_id"]]
        print(f"\n=== Draft {number}: customer {c['customer_id']}, {c['buyer_type']}, "
              f"{c['orders']} order(s), {c['days_quiet']} days quiet ===")
        print(f"Written by: {d['source']}, attempt {d['attempts']}")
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
    show_drafts(state)


if __name__ == "__main__":
    main()
