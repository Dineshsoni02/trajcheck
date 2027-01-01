# Architecture

## Now (M0)

`src/trajcheck/schema.py` is the whole library: pydantic models for one recorded run, a strict loader, and `happens_before`. It imports only pydantic, so a recorded run can be read without LangGraph.

`examples/shop_agent` and `prior_art/` are outside the package and are not in the built wheel.

## Next, if option A in PRIOR_ART.md is chosen

```text
LangGraph agent -> recorder -> trajectory.v1 -> gate checks -> pytest result
                      |                     \-> export for agentverify
                      +-- risky tool without a stub: error before it runs
```

The recorder would be the only part that knows LangGraph. It needs two sources: callbacks, for tools that really started and for retries, and the graph's own stream or result, for pauses.
