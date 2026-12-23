import pytest

from app.modules.incidents.state_machine import Action, State, next_state


def run(results):
    """Feed a list of True/False check results through the machine."""
    state, failures, successes, actions = State.HEALTHY, 0, 0, []
    for ok in results:
        step = next_state(state, failures, successes, ok)
        state, failures, successes = step.state, step.failures, step.successes
        actions.append(step.action)
    return state, actions


F, S = False, True


@pytest.mark.parametrize(
    ("results", "expected_state"),
    [
        ([S], State.HEALTHY),
        ([F], State.DEGRADED),
        ([F, F], State.DEGRADED),
        ([F, F, S], State.HEALTHY),
        ([F, F, F], State.DOWN),
        ([F, F, F, S], State.RECOVERING),
        ([F, F, F, S, F], State.DOWN),
        ([F, F, F, S, S], State.HEALTHY),
    ],
)
def test_states(results, expected_state):
    assert run(results)[0] == expected_state


def test_one_incident_per_outage_even_if_it_flaps_while_down():
    _, actions = run([F, F, F, F, S, F, F, S, S])
    assert actions.count(Action.OPEN_INCIDENT) == 1
    assert actions.count(Action.RESOLVE_INCIDENT) == 1
    assert actions[2] == Action.OPEN_INCIDENT
    assert actions[-1] == Action.RESOLVE_INCIDENT


def test_two_failures_then_success_never_opens_an_incident():
    _, actions = run([F, F, S, F, F, S])
    assert set(actions) == {Action.NONE}


def test_thresholds_can_be_changed():
    step = next_state(State.HEALTHY, 0, 0, False, failure_threshold=1)
    assert step.action == Action.OPEN_INCIDENT
