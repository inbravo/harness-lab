"""Hello world: which tools does the agent pick on each run?

Usage:
    python check_tool_call_order_variation.py

Flow of one run:

    question + names and docstrings of the tools
                        │
                        ▼
        ┌──►  MODEL reads everything so far
        │               │
        │         random draw      ◄── temperature shapes the odds,
        │          ┌────┴─────┐        so runs can differ
        │     "call a tool"  "answer now"
        │          │            │
        │          ▼            ▼
        │     PYTHON runs    MODEL writes the final
        │     that function  answer, and the run ends
        │          │
        └── result ┘

    The model only writes the tool's name. Python does the running.
"""
# ─────────────────────────────────────────────────────
# Author   : Amit Dixit
# GitHub   : https://github.com/inbravo
# Web      : https://inbravo.github.io
# LinkedIn : https://www.linkedin.com/in/inbravo/
# ─────────────────────────────────────────────────────

from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_ollama import ChatOllama


# Step 1: write the tools (plain Python functions)
def check_logs() -> str:
    """Read the service logs."""
    print("Reading logs...")
    return "Process was killed. Exit code 137."

def check_metrics() -> str:
    """Read the service memory usage."""
    print("Reading metrics...")
    return "Memory is at 98 percent."


def check_deploys() -> str:
    """List recent deployments of the service."""
    print("Reading deployments...")
    return "No deployments this week."


def check_alerts() -> str:
    """List open alerts for the service."""
    print("Reading alerts...")
    return "One alert: pod restarted 3 times."


# Step 2: give the model and the tools to the agent
# temperature: 0 = same choice every time, higher = more random
model = ChatOllama(model="qwen2.5:latest", temperature=1.0)
agent = create_agent(model, tools=[check_logs, check_metrics, check_deploys, check_alerts])

# Step 3: ask the same question several times and print the tools it picked
#
# reply["messages"] holds the whole conversation in order:
#     [0]   the question
#     [1]   model: "call check_logs"
#     [2]   tool result
#     ...
#     [-1]  model: final answer
for run in range(1, 9):
    reply = agent.invoke({"messages": "The payment-api service keeps restarting. Find out why."})
    tools_used = [message.name for message in reply["messages"] if message.type == "tool"]
    print(f"run {run}: {tools_used}")
    print(f"answer: {reply['messages'][-1].content}\n") 
