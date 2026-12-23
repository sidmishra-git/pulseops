"""The incident state machine, as a pure function: same input, same output, no database.

    HEALTHY --fail--> DEGRADED --3rd fail in a row--> DOWN        (open incident)
    DEGRADED --success--> HEALTHY
    DOWN --success--> RECOVERING --2nd success in a row--> HEALTHY (resolve incident)
    RECOVERING --fail--> DOWN
"""

from dataclasses import dataclass
from enum import StrEnum


class State(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    DOWN = "down"
    RECOVERING = "recovering"


class Action(StrEnum):
    NONE = "none"
    OPEN_INCIDENT = "open_incident"
    RESOLVE_INCIDENT = "resolve_incident"


@dataclass(frozen=True)
class Transition:
    state: State
    failures: int
    successes: int
    action: Action = Action.NONE


def next_state(
    state: State,
    failures: int,
    successes: int,
    ok: bool,
    failure_threshold: int = 3,
    recovery_threshold: int = 2,
) -> Transition:
    if state in (State.HEALTHY, State.DEGRADED):  # no incident is open
        if ok:
            return Transition(State.HEALTHY, 0, 0)
        failures += 1
        if failures >= failure_threshold:
            return Transition(State.DOWN, failures, 0, Action.OPEN_INCIDENT)
        return Transition(State.DEGRADED, failures, 0)

    # DOWN or RECOVERING: an incident is open
    if not ok:
        return Transition(State.DOWN, failures + 1, 0)
    successes += 1
    if successes >= recovery_threshold:
        return Transition(State.HEALTHY, 0, 0, Action.RESOLVE_INCIDENT)
    return Transition(State.RECOVERING, failures, successes)
