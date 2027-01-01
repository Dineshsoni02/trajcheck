# Architecture

| Module | Job |
|---|---|
| `schema.py` | The `trajectory.v1` models, a strict loader, `happens_before`. Imports only pydantic |
| `_langgraph.py` | The adapter: callbacks, the tool guard, calling and resuming the graph. **The only module that touches LangGraph and LangChain internals** |
| `recorder.py` | `Recorder` and `Run`: matches answers to pauses, decides how a run ended. Sync and async share one generator |
| `answers.py` | `approve`, `edit`, `reject`, and the pause formats of LangChain's approval middleware |
| `stubs.py` | `returns`, `calls`, `fails`, `runs_for_real` |
| `gate.py` | The gate check. Works on a `Trajectory` alone, so it is tested without LangGraph |
| `redact.py` | Replaces keys, emails and phone numbers before `run.save` writes |
| `pytest_plugin.py` | The `trajcheck` fixture, and the recorded run in failure output |
| `errors.py` | Errors and the warning for unused stubs |

## How a run is recorded

1. The recorder calls the graph. A callback handler notes each node, tool and model call as it starts and ends.
2. When the graph returns with open pauses, the recorder takes the scripted answers and resumes it. Each call to the graph is one `segment`.
3. At the end, the notes become a `Trajectory`, which validates itself.

## How tools are guarded

While recording, `BaseTool.run` and `BaseTool.arun` are replaced. All ways to call a LangChain tool pass through one of them. Before a tool body can run, the guard refuses it if it is not declared, or if it is risky and has no stub. A stub runs as a copy of the tool with another body, so arguments are still checked and converted.

`tool.func(...)` skips those methods, so it is refused for risky tools too.

The error is kept and raised again at the end, because agents often catch tool errors.

**Not covered:** a side effect in plain code that is not a LangChain tool, and a risky tool whose class is called through `_run()` directly.

The replacement is global to the process, so only one recording can run at a time. A second one is refused. `pytest-xdist` is fine, since its workers are processes.
