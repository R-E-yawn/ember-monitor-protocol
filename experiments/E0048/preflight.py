"""Credential interlock for this code-only edition."""


def key():
    raise RuntimeError("The archived paid launcher is disabled in this code-only edition. Use smoke.py for a local run.")
