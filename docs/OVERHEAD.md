# Recording overhead

`PYTHONPATH=examples uv run python tests/overhead.py`

Measured on 2027-01-01 on an Apple M1 Pro (10 cores, 16 GB), macOS 27.3, Python 3.12.16, LangGraph 1.3.6, in-memory checkpointer.

**The machine was busy with other work**, with load averages of 37 and 39 on 10 cores, so the wall times are unreliable. Processor time depends less on other programs. Run the command on a quiet machine for clean numbers.

The two last runs:

Medians of 300 runs. 1-minute load average at the start: 37.

| Agent | Plain, wall | Recorded, wall | Added, wall | Added, wall, p95 | Added, CPU |
|---|---|---|---|---|---|
| One approved call | 3.2 ms | 3.7 ms | 0.5 ms | 4.3 ms | 0.5 ms |
| One approved call, async | 2.6 ms | 3.4 ms | 0.7 ms | 2.6 ms | 0.7 ms |
| 50 harmless calls, no pause | 8.4 ms | 10.9 ms | 2.2 ms | 12.0 ms | 2.2 ms |

Medians of 300 runs. 1-minute load average at the start: 39.

| Agent | Plain, wall | Recorded, wall | Added, wall | Added, wall, p95 | Added, CPU |
|---|---|---|---|---|---|
| One approved call | 3.2 ms | 3.6 ms | 0.4 ms | 3.1 ms | 0.4 ms |
| One approved call, async | 3.3 ms | 4.1 ms | 0.7 ms | 3.2 ms | 0.8 ms |
| 50 harmless calls, no pause | 6.9 ms | 9.1 ms | 2.0 ms | 8.1 ms | 2.0 ms |

Four earlier runs, under loads of 54 to 79, gave 0.6 to 0.8 ms of processor time for one approved call, 1.0 to 1.7 ms async, and 2.6 to 3.6 ms for 50 calls. Two more had no processor time.

- Recorded and plain runs alternate. The agents do nothing but call tools, and the plain run also answers the pause and reads the final state.
- "Added" is the median of the differences between neighbouring runs, so it is not the difference of the two medians.
- "Recorded" includes building the recorder and the gate check.
- A real agent waits for a model for much longer than this, and a test with a scripted model is dominated by LangGraph itself.
- Importing trajcheck is not included. It imports LangGraph, which a LangGraph project has to import anyway.
