"""A0 — the model client, and nothing else lives here yet.

``VLLMCaller`` is the production ``ModelCaller``; the planner and the I1
orchestrator only ever see that protocol, so every test injects a stub.
"""

from .client import ModelError, VLLMCaller, build_body

__all__ = ["ModelError", "VLLMCaller", "build_body"]
