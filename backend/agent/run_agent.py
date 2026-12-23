"""
Run the win-back agent in the terminal.

Run from any folder:  python backend/agent/run_agent.py
"""
import sys
from pathlib import Path

# Lets "agent" and "ml" be imported from any folder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.graph import build_graph  # noqa: E402


def main():
    state = {"customers": [], "drafts": [], "problems": [], "decisions": [], "results": []}
    print("State before:", state)

    # "updates" shows what each node returned, "values" shows the full state after it
    for mode, data in build_graph().stream(state, stream_mode=["updates", "values"]):
        if mode == "values":
            state = data
            continue
        for node, changes in data.items():
            print(f"\nNode '{node}' changed: {', '.join(changes)}")

    print("\nState after:")
    for field, items in state.items():
        print(f"  {field}: {len(items)} item(s)")
        for item in items:
            print(f"    {item}")


if __name__ == "__main__":
    main()
