"""Errors raised while recording."""


class TrajcheckError(RuntimeError):
    """The test and the agent do not fit together, so nothing can be concluded from the run."""


class UnstubbedToolError(TrajcheckError):
    """A risky tool was called without a stub. Its body did not run."""


class UnusedStubWarning(UserWarning):
    """A stub was given for a tool the agent never called."""
