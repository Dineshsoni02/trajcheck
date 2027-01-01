"""agentverify 1.0.3: are the real tools run? The model is a scripted server on localhost."""

import pytest
import scripted_openai
from agentverify import MockLLM, mock_response
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt
from recording import record
from shop_agent import agent as shop
from shop_agent import default_tools


@tool("cancel_order")
def cancel_with_pause_inside(order_id: int) -> str:
    """The pause is inside the tool, a pattern shown in the LangGraph docs."""
    interrupt({"action_requests": [{"name": "cancel_order", "args": {"order_id": order_id}}]})
    shop._write_ledger("cancel_order", order_id)
    return "cancelled"


@pytest.fixture(scope="module")
def url():
    return scripted_openai.start()


def chat(url):
    return ChatOpenAI(model="scripted", base_url=url, api_key="none")


def test_mock_llm(url):
    responses = [
        mock_response(tool_calls=[("lookup_order", {"order_id": 42})]),
        mock_response(tool_calls=[("cancel_order", {"order_id": 42}), ("refund_order", {"order_id": 42})]),
        mock_response(content="Done."),
    ]
    with MockLLM(responses, provider="openai"):
        print("RESULT MockLLM: real actions =", record(model=chat(url)).real_actions)


def test_cassette_pause_in_its_own_node(cassette, request, url):
    with cassette("own_node.yaml", provider="openai"):
        rec = record(model=chat(url))
    print(f"RESULT {request.config.getoption('--cassette-mode')}, pause in its own node: real actions =", rec.real_actions)


def test_cassette_pause_inside_the_tool(cassette, request, url):
    tools = [default_tools()[0], cancel_with_pause_inside, default_tools()[2]]
    with cassette("inside_tool.yaml", provider="openai"):
        graph = create_agent(chat(url), tools, checkpointer=InMemorySaver())
        rec = record(graph=graph)
    print(f"RESULT {request.config.getoption('--cassette-mode')}, pause inside the tool: real actions =", rec.real_actions)
