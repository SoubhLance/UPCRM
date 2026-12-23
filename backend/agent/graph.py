"""The graph: which nodes exist and in what order they run.

Plan: pick -> draft -> check -> approve -> send -> log   (only pick exists so far)
"""
from langgraph.graph import END, START, StateGraph

from agent.nodes import pick
from agent.state import WinBackState


def build_graph():
    builder = StateGraph(WinBackState)
    builder.add_node("pick", pick)
    builder.add_edge(START, "pick")
    builder.add_edge("pick", END)
    return builder.compile()
