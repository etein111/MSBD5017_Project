"""A6 — configuration profiles A / B / C / L (plan.md §B.3).

Four profiles share the same ``MetricsTable``, model and prompt framing; only
three knobs move:

===========  ==================  ==================  ==========
profile      PIT                 output              anchor
===========  ==================  ==================  ==========
A            off                 free text           none
B            strict              typed SignalPlan    none
C            strict              typed SignalPlan    commit
L            leaky (control)     typed SignalPlan    commit
===========  ==================  ==================  ==========

Two facts are enforced here rather than merely documented:

* ``C.reuses == "B"`` must share B's ``(pit, output)`` — checked at import, so
  "C only anchors B's artifacts" cannot drift into "C re-decides";
* ``production_knobs`` names exactly what the runner may read while producing,
  so the anchoring knob cannot leak back into the decision path.

A' (PIT-off **and** typed output, the extra control that would separate the
output contract from PIT enforcement) is cut from the 3-week scope. plan.md
§B.3 and ``docs/impl_log.md`` §5.8 record the resulting A-vs-B confound.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class ProfileError(ValueError):
    """A profile is misconfigured, or its run cannot be assembled."""


#: ``StrEnum`` rather than ``(str, Enum)`` (which the older ``schemas.plan``
#: classes use): the wire format is identical, and it is what the current ruff
#: wants (UP042). Keeping the new package lint-clean means the gate stays useful.
class PitMode(StrEnum):
    """How the tool layer treats a query that reaches past the cutoff."""

    STRICT = "strict"
    LEAKY = "leaky"
    OFF = "off"


class OutputContract(StrEnum):
    """What the model is asked to emit."""

    FREE_TEXT = "free-text"
    SIGNAL_PLAN = "signal-plan"


class AnchorMode(StrEnum):
    """Whether finished artifacts are committed to the anchor."""

    NONE = "none"
    COMMIT = "commit"


@dataclass(frozen=True)
class Profile:
    id: str
    pit: PitMode
    output: OutputContract
    anchor: AnchorMode
    reuses: str | None = None
    note: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            raise ProfileError("profile id must be non-empty")
        if self.reuses == self.id:
            raise ProfileError(f"profile {self.id} cannot reuse itself")

    @property
    def production_knobs(self) -> tuple[PitMode, OutputContract]:
        """The only knobs ``runner.produce`` is allowed to read."""
        return (self.pit, self.output)


PROFILES: dict[str, Profile] = {
    "A": Profile(
        id="A",
        pit=PitMode.OFF,
        output=OutputContract.FREE_TEXT,
        anchor=AnchorMode.NONE,
        note="current practice: no PIT, prose output, no anchoring",
    ),
    "B": Profile(
        id="B",
        pit=PitMode.STRICT,
        output=OutputContract.SIGNAL_PLAN,
        anchor=AnchorMode.NONE,
        note="isolates PIT enforcement with a typed plan and no anchor",
    ),
    "C": Profile(
        id="C",
        pit=PitMode.STRICT,
        output=OutputContract.SIGNAL_PLAN,
        anchor=AnchorMode.COMMIT,
        reuses="B",
        note="complete system: anchors B's artifacts unchanged",
    ),
    "L": Profile(
        id="L",
        pit=PitMode.LEAKY,
        output=OutputContract.SIGNAL_PLAN,
        anchor=AnchorMode.COMMIT,
        note="positive control: the cutoff is violated on purpose and recorded",
    ),
}


def _check_reuse(profiles: Mapping[str, Profile]) -> None:
    """A reusing profile must run the same production as its source."""
    for item in profiles.values():
        if item.reuses is None:
            continue
        source = profiles.get(item.reuses)
        if source is None:
            raise ProfileError(
                f"profile {item.id} reuses {item.reuses!r}, which is not registered"
            )
        if item.production_knobs != source.production_knobs:
            raise ProfileError(
                f"profile {item.id} must share (pit, output) with {item.reuses}: "
                f"{item.production_knobs} != {source.production_knobs}"
            )


_check_reuse(PROFILES)


def profile(profile_id: str) -> Profile:
    try:
        return PROFILES[profile_id]
    except KeyError:
        raise ProfileError(
            f"unknown profile {profile_id!r}; A6 defines {sorted(PROFILES)}"
        ) from None


__all__ = [
    "PROFILES",
    "AnchorMode",
    "OutputContract",
    "PitMode",
    "Profile",
    "ProfileError",
    "profile",
]
