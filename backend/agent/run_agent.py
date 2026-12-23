"""
Run the win-back agent in the terminal.

Approved emails go only to the TEST_EMAILS addresses, through send_email(),
which sends nothing while DRY_RUN is on.

Run from any folder:
    python backend/agent/run_agent.py                   a new run, prints its run ID
    python backend/agent/run_agent.py --resume RUN_ID   go on with a paused run

The run pauses at every draft and waits for approve, reject or edit. Type q to stop:
the run is saved and can be resumed later, without writing the drafts again.

Only one run is active in total, here and in the API. While a run is open here, the API
shows it as "working" and cannot answer or cancel it.
"""

import argparse
import sys
import uuid
from pathlib import Path

# Lets "agent" and "ml" be imported from any folder
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.types import Command  # noqa: E402

from agent import runs  # noqa: E402
from agent.graph import EMPTY_STATE, build_graph, run_config, sqlite_checkpointer  # noqa: E402
from agent.tables import prepare_tables  # noqa: E402


def show_rejected(state, problems):
    """Print what check rejected, before a redraft replaces it."""
    found = {p["customer_id"]: p["problems"] for p in problems}
    for d in state["drafts"]:
        if d["customer_id"] in found:
            print(
                f"\n--- REJECTED: customer {d['customer_id']}, attempt {d['attempts']}, "
                f"{d['provider'] or d['source']} ---"
            )
            for problem in found[d["customer_id"]]:
                print(f"  problem: {problem}")
            print(f"Subject: {d['subject']}\n\n{d['body']}\n")


def run_until_pause(graph, run_input, config):
    """Run the graph until it pauses at approve or ends. Prints what each node did."""
    state = None
    for mode, data in graph.stream(
        run_input, config, stream_mode=["updates", "values"]
    ):
        if mode == "values":
            state = data
            continue
        for node, changes in data.items():
            if node == "__interrupt__" or not changes:
                continue
            print(
                f"Node '{node}' returned:",
                ", ".join(f"{len(v)} {k}" for k, v in changes.items()),
            )
            if node == "check" and state:
                show_rejected(state, changes["problems"])
            if node == "send":
                r = changes["results"][-1]  # only the customer number, never the address
                print(f"  customer {r['customer_id']}: {r['status']}"
                      + (f" ({r['reason']})" if r["reason"] else ""))
                if r["status"] == "unknown":
                    print("  CHECK the test mailbox: this email may or may not have gone out.")


def show_question(q, number, total):
    print(
        f"\n=== Draft {number} of {total}: customer {q['customer_id']}, {q['buyer_type']}, "
        f"{q['orders']} order(s), {q['days_quiet']} days quiet ==="
    )
    print(f"Problems: {'; '.join(q['problems']) or 'none'}")
    print(f"Subject: {q['subject']}\n\n{q['body']}\n")


def ask(q):
    """Return the answer for approve, or None to stop and keep the run paused."""
    while True:
        choice = (
            input("[a]pprove, [r]eject, [e]dit or [q]uit and resume later: ")
            .strip()
            .lower()
        )
        if choice == "q":
            return None
        if choice == "a":
            if q["problems"]:
                print(
                    "This draft has problems and cannot be approved. Edit or reject it."
                )
                continue
            return {"action": "approve"}
        if choice == "r":
            reason = input("Short reason: ").strip()
            if reason:
                return {"action": "reject", "reason": reason}
            print("A reason is needed.")
        if choice == "e":
            print(f"Current message: {q['message']}")
            subject = input("New subject (Enter keeps it): ").strip() or q["subject"]
            message = (
                input("New message, 2 or 3 sentences (Enter keeps it): ").strip()
                or q["message"]
            )
            return {"action": "edit", "subject": subject, "message": message}


def show_decisions(values):
    print("\n=== Decisions ===")
    for d in values["decisions"]:
        print(
            f"customer {d['customer_id']}: {d['decision']}"
            + (f" ({d['reason']})" if d["reason"] else "")
        )


def show_summary(values):
    print("\n=== Summary ===")
    for key, count in values.get("summary", {}).items():
        print(f"{key}: {count}")


def drive(graph, config, answer_fn):
    """Go on until the run is finished, or answer_fn returns None to pause.

    A run that stopped between steps (a crash) has steps left but no question:
    those steps are run, not reported as finished.
    Returns True when the run is finished.
    """
    while True:
        snapshot = graph.get_state(config)
        if snapshot.interrupts:
            question = snapshot.interrupts[0].value
            number = len(snapshot.values["decisions"]) + 1
            show_question(question, number, len(snapshot.values["drafts"]))
            answer = answer_fn(question)
            if answer is None:
                return False
            run_until_pause(graph, Command(resume=answer), config)
        elif snapshot.next:
            print(f"Steps left: {', '.join(snapshot.next)}. Going on.")
            run_until_pause(graph, None, config)
        else:
            show_decisions(snapshot.values)
            show_summary(snapshot.values)
            return True


def main():
    sys.stdout.reconfigure(errors="replace")  # an emoji must not crash an old terminal
    parser = argparse.ArgumentParser(description="Win-back agent")
    parser.add_argument("--resume", metavar="RUN_ID", help="go on with a paused run")
    args = parser.parse_args()

    prepare_tables()  # the backend may not have started since the last update
    run_id = args.resume or uuid.uuid4().hex[:12]
    try:
        with runs.open_in_terminal(run_id, resume=bool(args.resume)):
            work(run_id)
    except (runs.RunNotFound, runs.RunConflict) as error:
        sys.exit(str(error))


def work(run_id):
    config = run_config(run_id)
    with sqlite_checkpointer(runs.CHECKPOINT_FILE) as checkpointer:
        graph = build_graph(checkpointer)
        if graph.get_state(config).values:
            print(
                f"Resuming run {run_id}. The saved drafts are used, the LLM is not called."
            )
        else:
            print(f"Run ID: {run_id}")
            run_until_pause(graph, EMPTY_STATE, config)

        if drive(graph, config, ask):
            print(f"\nRun {run_id} is finished.")
        else:
            print(f"\nPaused. Resume with:  python backend/agent/run_agent.py --resume {run_id}")


if __name__ == "__main__":
    main()
