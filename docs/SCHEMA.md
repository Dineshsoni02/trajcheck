# The `trajectory.v1` schema

A trajectory is the ordered record of one trial of an agent. The models are in `src/trajcheck/schema.py`. The JSON Schema is in `docs/trajectory.v1.schema.json`; a test fails if the two differ.

**Status:** written by the recorder. Real recordings needed one correction to `happens_before` (see "Versions") and none to the fields.

## Top level

| Field | Meaning |
|---|---|
| `schema_version` | Always `"trajectory.v1"` |
| `framework`, `framework_version` | For example `"langgraph"`, `"1.3.6"` |
| `status` | `completed`, `paused` (still waiting for a person) or `error` |
| `error` | Type and message. Set only when `status` is `error` |
| `events` | Everything that happened, in recorded order |
| `final_state` | The graph's last state, if kept |
| `metadata` | Free-form, for example the case name or prompt version |

A run with an unanswered pause can never be `completed`.

## Fields on every event

| Field | Meaning |
|---|---|
| `kind` | Which event this is |
| `seq` | 0, 1, 2, ... in recorded order |
| `turn` | Which user message it belongs to |
| `segment` | Goes up by one each time the graph is called: for a new user turn or a resume |
| `path` | Where in the graph it happened (see "Order"). Empty for events from outside the graph |
| `at` | Time with a time zone, if known |

## Events

| `kind` | Meaning | Main fields |
|---|---|---|
| `user_message` | The user said something | `text` |
| `model_message` | The model answered | `text`, `tool_calls`, `model`, `usage` |
| `node_run` | A graph node ran once | `node`, `attempt`, `outcome`, `error`, `duration_ms` |
| `tool_run` | A tool, or its stub, **really started** | `name`, `args`, `call_id`, `attempt`, `outcome`, `result`, `error`, `stubbed` |
| `pause` | The graph stopped for a person | `pause_id`, `payload`, `requests` |
| `resume` | The answer to one pause | `pause_id`, `value`, `decisions` |

`outcome` is `ok`, `error` or `paused`. A tool that pauses inside itself gives one `tool_run` with `paused`, then another after the answer.

### Asked for, and run, are different

A call in `model_message.tool_calls` is only a request. It counts as run only if there is a `tool_run`. In LangGraph both an executed and a rejected call usually leave a tool message, so messages cannot tell them apart.

### What a pause asked about

`requests` lists the tool and arguments the person was asked about. `decisions` has one answer per request, in the same order: `approve`, `edit` (with the new call), `reject` or `respond`.

LangGraph lets a pause carry **any** value. LangChain's `HumanInTheLoopMiddleware` names the tools; a hand-written pause may not. If the recorder cannot tell, `requests` is `null`. **A gate check must then report "cannot tell", never "passed".**

## Order

Parallel work has no order, and the schema must not invent one. `seq` is only the order of recording.

`path` is a list of frames from the outermost graph inwards. Each has the superstep (`step`), the node name, and the task. `happens_before(a, b)` is true only when the order is certain:

1. Different `segment`: the lower one is first. The earlier call had returned before the later one began.
2. Otherwise, at the first frame that differs: a different `step` decides the order; the same `step` with a different `task` means parallel, so no order.
3. Otherwise both are in the same strand, and `seq` decides.

If an event inside the graph has an empty `path`, its place is unknown, and it has no order with other work in its segment. That happens for a tool called from a thread that does not carry LangGraph's context.

If one node or tool calls several graphs, each of those graph runs gets a frame of its own, because their step numbers all start again. The recorder claims no order between them.

Several tool calls from one model message each get their own frame with the same step, even if a node ran them one after another. This matches the plan: parallel calls have no order between them.

## What the JSON may hold

Only plain JSON values. NaN, infinity, sets, bytes and objects are refused, so a file always loads back identical. The recorder must convert richer tool results. Unknown fields are refused.

**Trajectories can hold secrets and personal data.** The schema does not redact.

## Versions

- `parse_trajectory` reads `trajectory.v1` only. For anything else it raises `UnsupportedSchemaVersionError`, naming both versions.
- Any change to the format, even a new optional field, needs a new version: older releases refuse unknown fields. Each change gets a note here on how to migrate.

Changes before the first tag, both on 2027-01-01:

- `happens_before` no longer uses `seq` for events whose place in the graph is unknown.
- `pause_id` and `task` are short names such as `pause:1` and `execute:1`, unique within one trajectory. LangGraph's own ids change on every run, which made two recordings impossible to compare.

## Facts about LangGraph behind these choices

Each is an automated test, run on every supported version.

| Fact | Effect | Test |
|---|---|---|
| After a resume, the step number and task are the same as before the pause | `segment` is needed to tell before from after | `test_langgraph_keeps_step_and_task_after_a_resume` |
| A pause in a subgraph is reported at every level, with the same id | The recorder keeps the innermost one | `test_langgraph_reports_a_subgraph_pause_at_every_level` |
| After a resume, finished parallel nodes appear in the task stream again | The recorder uses callbacks, which are not called for them | `test_langgraph_task_stream_shows_finished_work_again_after_a_resume` |
| A failed attempt that was retried is not in the task stream | The same | `test_langgraph_task_stream_hides_a_retried_attempt` |
| `tool.run()` inside a node does not reach the graph's callbacks | The recorder also hooks into `BaseTool.run` and `arun` | `test_langgraph_calls_no_callbacks_for_a_tool_started_with_run` |

One more, seen in the version matrix: on LangGraph 1.2.0 and 1.2.12 the saved state still lists answered pauses, and can look finished while the graph waits. On 1.2.25 it does not. So the recorder reads open pauses from the graph's output. `test_a_node_that_asks_again_after_a_bad_answer` covers it.

## Not covered

- Tool calls the model wrote as broken JSON (LangChain keeps these apart).
- Images and other non-text content.
- Streaming chunks.
