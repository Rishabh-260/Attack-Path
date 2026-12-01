import unittest

from attack_path.lab import (
    HOSTS,
    SCENARIOS,
    Action,
    HostId,
    Outcome,
    ProfileUnavailable,
    Role,
    State,
    apply_action,
)


def initial_state(scenario, role=Role.PARTICIPANT, **overrides):
    controls = {control.id: True for control in scenario.controls}
    controls.update(overrides)
    return State(role, controls, (scenario.entry,), scenario.entry)


def profile(host):
    return HOSTS[host].profile


class ScenarioTests(unittest.TestCase):
    def test_each_scenario_progresses_to_the_restricted_context(self):
        for scenario in SCENARIOS.values():
            with self.subTest(scenario=scenario.id):
                state = initial_state(scenario)
                for step in scenario.steps:
                    state, result = apply_action(scenario, state, step.action, step.target, profile)
                    self.assertEqual(result.outcome, Outcome.ADVANCED)
                self.assertEqual(state.stage, len(scenario.steps))
                self.assertEqual(state.context, HostId.VAULT)
                self.assertNotEqual(state.identity, "demo-employee")

    def test_every_corrected_control_blocks_its_stage(self):
        for scenario in SCENARIOS.values():
            for control in scenario.controls:
                with self.subTest(scenario=scenario.id, control=control.id):
                    state = initial_state(scenario, **{control.id: False})
                    for step in scenario.steps:
                        advanced, result = apply_action(
                            scenario, state, step.action, step.target, profile
                        )
                        if step.control == control.id:
                            self.assertEqual(result.outcome, Outcome.BLOCKED)
                            self.assertIs(state, advanced)
                            self.assertEqual(result.message, control.block_message)
                            break
                        self.assertEqual(result.outcome, Outcome.ADVANCED)
                        state = advanced
                    else:
                        self.fail("Control did not gate a stage")

    def test_disallowed_and_out_of_order_actions_leave_state_unchanged(self):
        scenario = SCENARIOS["misplaced-report"]
        observer = initial_state(scenario, Role.OBSERVER)
        result, finding = apply_action(scenario, observer, Action.DISCOVER, scenario.entry, profile)
        self.assertIs(observer, result)
        self.assertEqual(finding.outcome, Outcome.OBSERVED)
        result, finding = apply_action(
            scenario, observer, Action.REVIEW_EXPOSURE, scenario.entry, profile
        )
        self.assertIs(observer, result)
        self.assertEqual(finding.outcome, Outcome.DENIED)

        participant = initial_state(scenario)
        result, finding = apply_action(scenario, participant, Action.INSPECT, HostId.VAULT, profile)
        self.assertIs(participant, result)
        self.assertEqual(finding.outcome, Outcome.DENIED)
        result, finding = apply_action(
            scenario, participant, Action.CHECK_ACCESS, scenario.entry, profile
        )
        self.assertIs(participant, result)
        self.assertEqual(finding.outcome, Outcome.OUT_OF_ORDER)

    def test_fixture_failure_does_not_advance_and_inspection_can_retry(self):
        scenario = SCENARIOS["misplaced-report"]
        state = initial_state(scenario)
        state, _ = apply_action(scenario, state, Action.DISCOVER, HostId.PORTAL, profile)

        def unavailable(_host):
            raise ProfileUnavailable

        result, finding = apply_action(scenario, state, Action.INSPECT, HostId.REPORTS, unavailable)
        self.assertIs(state, result)
        self.assertEqual(finding.outcome, Outcome.UNAVAILABLE)
        result, finding = apply_action(scenario, state, Action.INSPECT, HostId.REPORTS, profile)
        self.assertEqual(result.stage, 2)
        self.assertEqual(finding.profile, HOSTS[HostId.REPORTS].profile)
