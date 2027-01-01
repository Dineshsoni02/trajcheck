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
