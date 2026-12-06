"""Engine outcomes that are not a normal check result."""


class Escalate(Exception):
    """The engine cannot decide: the check must be re-run on the larger model
    with the full markdown rules (tasks/irrm-check-procedure.md, Escalation)."""
