"""The graph: which nodes exist and in what order they run.

Plan: pick -> draft -> check -> approve -> send -> log   (send and log are stage 4)
"""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from agent.nodes import all_decided, approve, check, draft, needs_redraft, pick
from agent.state import WinBackState

# The saved runs. backend/db/ is in .gitignore. The state has no names or email addresses.
CHECKPOINT_FILE = Path(__file__).resolve().parents[1] / "db" / "agent_runs.sqlite"


def build_graph(checkpointer=None):
    """Without a checkpointer the run cannot pause, so approve needs one."""
    builder = StateGraph(WinBackState)
    builder.add_node("pick", pick)
    builder.add_node("draft", draft)
    builder.add_node("check", check)
    builder.add_node("approve", approve)
    builder.add_edge(START, "pick")
    builder.add_edge("pick", "draft")
    builder.add_edge("draft", "check")
    # A conditional edge: go back to draft once if a draft failed, else ask a person
    builder.add_conditional_edges("check", needs_redraft, {True: "draft", False: "approve"})
    # approve asks about one draft each time, so it runs again until all are decided
    builder.add_conditional_edges("approve", all_decided, {True: END, False: "approve"})
    return builder.compile(checkpointer=checkpointer)


@contextmanager
def sqlite_checkpointer(path: Path = CHECKPOINT_FILE):
    """A checkpointer that saves every step of every run in one SQLite file. Use it with "with"."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, check_same_thread=False)) as connection:
        yield SqliteSaver(connection)
