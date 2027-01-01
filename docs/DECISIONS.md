# Decisions

Newest last. All dated 2027-01-01.

**1. Scope: waiting for the user.** PRIOR_ART.md recommends a much smaller library. No M1 code exists until the user picks an option.

**2. Two tools added to the comparison.** `agentverify` and `agentrial` were not in the plan. They turned out to overlap most, so leaving them out would have given the wrong answer. Plain pytest with LangChain's own test support was added as the "no library" case.

**3. Experiments are committed, and isolated.** Each tool has its own lockfile and environment, so none reaches `trajcheck`'s dependencies. Cost: lockfiles that will age. They are evidence for a date, and are not checked in CI.

**4. Experiments block the network instead of trusting settings.** This is how the LangSmith uploads were found. Cost: it works on macOS only.

**5. Pydantic for the schema.** It gives validation, JSON Schema and exact round trips. Cost: one runtime dependency, which LangChain already needs.

**6. A flat list of events, not a tree.** A pause cuts across nesting, and order matters most. `path` keeps the nesting.

**7. Parallel work has no order.** `happens_before` returns false both ways. This prevents an ungated tool that merely ran beside an approval step from looking approved. Cost: checks must handle "no order".

**8. `requests` can be unknown.** LangGraph pauses carry any value, so the schema does not guess which tool a pause was about. Cost: some users will have to supply a mapping.

**9. Unknown fields are refused, so every format change needs a new version.** A misspelled field must not be silently lost. Cost: old releases cannot read newer files, even for small additions.

**10. No file writing yet.** Trajectories can contain secrets, and redaction belongs to M1.

**11. LangGraph is a development dependency only.** The library does not import it yet. The version matrix (T-ADP-01) starts with the recorder.

**12. Gitleaks runs as a pinned, checksum-verified binary in CI,** not through its GitHub Action. One less third-party action to trust.

**13. Version 0.0.0 with the classifier `Private :: Do Not Upload`.** PyPI refuses packages with that classifier, so a release cannot happen by accident.

**14. Scope A confirmed by the user.** A small recorder, gate checks and fail-closed stubs. Decision 11 (LangGraph as a development dependency only) is replaced: the recorder needs `langgraph` and `langchain-core` at run time. They are what its users already have.

**15. LangGraph 1.1.6 to 1.3.x.** With the other packages at their newest versions, 1.0.0, 1.0.10, 1.1.0 and 1.1.3 failed on import inside LangGraph's own packages. 1.1.6 is the lowest version I ran successfully. CI runs seven versions, including all lower bounds together. The upper bound is a promise not to claim untested versions; it must be raised by hand.

**16. Tools are guarded by replacing `BaseTool.run` and `arun` while recording.** Callbacks alone miss `tool.run()` inside a node, and cannot put a stub in place. Cost: a global change during a recording, so one recording at a time per process.

**17. Every tool must be declared, not only risky ones.** An undeclared tool is refused. That catches a new risky tool nobody added to the list, and misspelled names. Cost: a longer list in the test setup.

**18. `runs_for_real()` exists.** A tool that pauses inside itself cannot be stubbed without removing its pause. The opt-in is visible in the test. Forgetting it is still an error.

**19. Answers state their meaning.** `approve(sends=True)` says both what the graph receives and that it means yes. Otherwise a project's own resume format would need a second reader function.

**20. A run must end as expected.** `expect` is `completed` unless the test says otherwise, so a paused or crashed agent cannot pass by accident.

**21. A second run after success is not a retry.** If a node fails after its tool succeeded, LangGraph runs the tool again: a real second action. Only a call that failed before is marked as retried.

**22. Three results, and "cannot tell" fails.** A safety check that passes when it does not know is worse than none. Cost: a correct agent whose pause says nothing useful fails until the project supplies `read_pause`.

**23. A tool that pauses inside itself and is rejected gives "cannot tell".** LangGraph starts it again, and only its code knows if it obeyed. Calling that "failed" would blame correct agents; "passed" would hide broken ones. Cost: a known false alarm for that shape.

**24. Arguments must match exactly,** also defaults the person did not see. Cost: a false alarm if code fills in harmless extras. The message shows both calls.

**25. The gate check is our own, without `agentverify`.** It needs single use, withdrawal, edits and retries together, and that library calls its rules provisional.

**26. The fixture needs one fixture from the project,** `trajcheck_recorder`. No configuration file and no command-line options.

**27. Failure messages are not redacted.** If the difference between two calls is a phone number, hiding it would make the message useless. Tests should use made-up data. Only `run.save` redacts.

**28. Private tag install, no token created.** See INSTALL.md. How CI in other private repositories gets access is the owner's decision.

**29. The export to `agentverify`'s format is not built.** The plan lists it under "should". No user needs it yet.

**30. S30 does not count as caught.** The list says a catch needs the same test to pass on the good agent, and there it gives "cannot tell" too. Counting it would raise the rate from 28 to 29 of 32 by bending a rule written beforehand.

**31. `run_inline` stays.** Without it, recording an async agent whose sync nodes hold every pool thread makes it hang. A test shows this.

**32. Calling `tool.func(...)` is a `TrajcheckError` if the tool has a stub,** and an `UnstubbedToolError` only if it has none. Saying "unstubbed" about a stubbed tool was wrong.

**33. Other private repositories commit a wheel.** It needs no key or token, and `uv.lock` pins its SHA-256. This replaces the deploy key I had suggested. Cost: a binary file in their history, replaced by hand.

**34. No release workflow yet.** With one in place, a tag could publish. RELEASING.md lists what it must contain.
