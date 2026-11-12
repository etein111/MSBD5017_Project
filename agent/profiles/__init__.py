"""A6 — the configuration matrix (plan.md §B.3).

Four profiles (A / B / C / L) over the same table, model and prompt framing:

* ``spec``    — the three knobs and the frozen profiles;
* ``runner``  — ``produce`` (reads only pit/output) and ``anchor`` (never calls
  the model), which together make "C reuses B" structural;
* ``anchoring`` — the receipt shape and the recording anchor (named so it does
  not shadow the exported ``anchor()`` function).
"""

from .anchoring import Anchor, AnchorReceipt, RecordingAnchor
from .runner import (
    FREE_TEXT_SYSTEM,
    PLANNER_SCHEMA,
    FreeTextAnalysis,
    LeakEntry,
    ModelCaller,
    Production,
    ProfileResult,
    RunnerDeps,
    anchor,
    free_text_messages,
    parse_analysis,
    produce,
    run,
)
from .spec import (
    PROFILES,
    AnchorMode,
    OutputContract,
    PitMode,
    Profile,
    ProfileError,
    profile,
)

__all__ = [
    "FREE_TEXT_SYSTEM",
    "PLANNER_SCHEMA",
    "PROFILES",
    "Anchor",
    "AnchorMode",
    "AnchorReceipt",
    "FreeTextAnalysis",
    "LeakEntry",
    "ModelCaller",
    "OutputContract",
    "PitMode",
    "Profile",
    "ProfileError",
    "ProfileResult",
    "Production",
    "RecordingAnchor",
    "RunnerDeps",
    "anchor",
    "free_text_messages",
    "parse_analysis",
    "produce",
    "profile",
    "run",
]
