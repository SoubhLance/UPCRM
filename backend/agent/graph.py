"""The graph: which nodes exist and in what order they run.

Plan: pick -> draft -> check -> approve -> send -> log
rewrite is a side step: approve -> rewrite -> approve. It has no other way out, so it can never send.
"""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from agent.nodes import after_approve, after_check, approve, check, draft, log, next_step, pick, rewrite, send
from agent.state import WinBackState

# The saved runs. backend/db/ is in .gitignore. The state has no names or email addresses.
CHECKPOINT_FILE = Path(__file__).resolve().parents[1] / "db" / "agent_runs.sqlite"

EMPTY_STATE = {
    "template": None,
    "audience": "all",
    "customers": [],
    "drafts": [],
    "problems": [],
    "rewrite": {},
    "decisions": [],
    "results": [],
    "summary": {},
}
RECURSION_LIMIT = 200  # every approve, reject or edit is one more step


def run_config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}, "recursion_limit": RECURSION_LIMIT}


def build_graph(checkpointer=None):
    """Without a checkpointer the run cannot pause, so approve needs one."""
    builder = StateGraph(WinBackState)
    builder.add_node("pick", pick)
    builder.add_node("draft", draft)
    builder.add_node("check", check)
    builder.add_node("approve", approve)
    builder.add_node("rewrite", rewrite)
    builder.add_node("send", send)
    builder.add_node("log", log)
    builder.add_edge(START, "pick")
    builder.add_edge("pick", "draft")
    builder.add_edge("draft", "check")
    # A conditional edge: go back to draft once if a draft failed, else go on
    steps = ["approve", "send", "log"]
    builder.add_conditional_edges("check", after_check, ["draft", *steps])
    # approve asks about one draft each time and send handles one decision each time,
    # so each runs again until its work is done
    builder.add_conditional_edges("approve", after_approve, ["rewrite", *steps])
    builder.add_edge("rewrite", "approve")
    builder.add_conditional_edges("send", next_step, steps)
    builder.add_edge("log", END)
    return builder.compile(checkpointer=checkpointer)


@contextmanager
def sqlite_checkpointer(path: Path = CHECKPOINT_FILE):
    """A checkpointer that saves every step of every run in one SQLite file. Use it with "with"."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, check_same_thread=False)) as connection:
        yield SqliteSaver(connection)
