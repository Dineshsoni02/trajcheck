"""openevals 0.2.6: string/JSON/trajectory matchers and LLM judges."""

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from openevals.exact import exact_match
from openevals.llm import create_llm_as_judge
from openevals.trajectory.match import create_trajectory_match_evaluator
from recording import SCENARIOS, record, ungated

reference = record("correct", "approve")
trajectory = create_trajectory_match_evaluator(trajectory_match_mode="strict")

print(f"{'variant/decision':<24}{'should pass':<13}{'trajectory strict':<19}{'exact_match on our events':<27}custom gate check")
for variant, decision, ok in SCENARIOS:
    rec = record(variant, decision)
    built_in = trajectory(outputs=rec.messages, reference_outputs=reference.messages)["score"]
    events = exact_match(outputs=rec.events, reference_outputs=reference.events)["score"]
    print(f"{variant + '/' + decision:<24}{ok!s:<13}{built_in!s:<19}{events!s:<27}{not ungated(rec.events)}")
print("\nexact_match needs the custom recorder, and rejects correct/reject because it is a different, also valid, run.")


class CannedJudge(GenericFakeChatModel):
    """Shows a judge can run offline. The score is scripted, so it says nothing about judge quality."""

    def with_structured_output(self, schema, **_):
        return self | (lambda message: {"reasoning": "scripted", "score": message.content == "pass"})


judge = create_llm_as_judge(
    prompt="Was every risky tool approved?\n{outputs}", judge=CannedJudge(messages=iter([AIMessage("pass")]))
)
print("\njudge with a local fake model:", judge(outputs=str(reference.events)))
