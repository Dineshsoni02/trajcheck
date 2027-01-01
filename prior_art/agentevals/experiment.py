"""agentevals 0.0.9: message matching, graph-step matching, and its thread extractor."""

from agentevals.graph_trajectory.strict import graph_trajectory_strict_match
from agentevals.graph_trajectory.utils import extract_langgraph_trajectory_from_thread
from agentevals.trajectory.match import create_trajectory_match_evaluator
from recording import SCENARIOS, record, ungated

reference = record("correct", "approve")
reference_steps = extract_langgraph_trajectory_from_thread(reference.graph, reference.config)["outputs"]
match = {
    mode: create_trajectory_match_evaluator(trajectory_match_mode=mode)
    for mode in ("strict", "unordered", "subset", "superset")
}

print("built in: each run compared with a reference from the correct agent (True = accepted)\n")
print(f"{'variant/decision':<24}{'should pass':<13}{'messages: strict':<18}{'graph steps: strict':<21}custom gate check")
for variant, decision, ok in SCENARIOS:
    rec = record(variant, decision)
    steps = extract_langgraph_trajectory_from_thread(rec.graph, rec.config)["outputs"]
    messages_ok = match["strict"](outputs=rec.messages, reference_outputs=reference.messages)["score"]
    steps_ok = graph_trajectory_strict_match(outputs=steps, reference_outputs=reference_steps)["score"]
    print(f"{variant + '/' + decision:<24}{ok!s:<13}{messages_ok!s:<18}{steps_ok!s:<21}{not ungated(rec.events)}")

wrong = record("wrong_gate", "approve")
print("\nwrong_gate under every message mode:",
      {m: f(outputs=wrong.messages, reference_outputs=reference.messages)["score"] for m, f in match.items()})
print("\nwhat the extractor keeps of a pause (the payload, so the tool asked about, is dropped):")
print("  steps  ", reference_steps["steps"])
print("  results", reference_steps["results"])
print("\nreal actions while evaluating the correct agent:", reference.real_actions)
