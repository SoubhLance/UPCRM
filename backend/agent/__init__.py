"""Win-back email agent built with LangGraph."""
import os

# LangSmith tracing would send the state to an outside service, so it is always off.
# This runs before any other agent file and wins over backend/.env.
for _name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[_name] = "false"
