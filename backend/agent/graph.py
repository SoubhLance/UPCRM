"""The graph: which nodes exist and in what order they run.

Plan: pick -> draft -> check -> approve -> send -> log   (the first three exist so far)
"""
from langgraph.graph import END, START, StateGraph

from agent.nodes import check, draft, needs_redraft, pick
from agent.state import WinBackState


def build_graph():
    builder = StateGraph(WinBackState)
    builder.add_node("pick", pick)
    builder.add_node("draft", draft)
    builder.add_node("check", check)
    builder.add_edge(START, "pick")
    builder.add_edge("pick", "draft")
    builder.add_edge("draft", "check")
    # A conditional edge: go back to draft once if a draft failed, else finish
    builder.add_conditional_edges("check", needs_redraft, {True: "draft", False: END})
    return builder.compile()
