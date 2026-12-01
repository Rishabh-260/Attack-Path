from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Callable


class HostId(StrEnum):
    PORTAL = "portal"
    REPORTS = "reports"
    DIRECTORY = "directory"
    VAULT = "vault"


class Action(StrEnum):
    DISCOVER = "discover"
    INSPECT = "inspect"
    REVIEW_EXPOSURE = "review_exposure"
    CHECK_ACCESS = "check_access"
    CHANGE_CONTEXT = "change_context"


class Role(StrEnum):
    PARTICIPANT = "participant"
    OBSERVER = "observer"


class Outcome(StrEnum):
    CREATED = "created"
    ADVANCED = "advanced"
    OBSERVED = "observed"
    DENIED = "denied"
    BLOCKED = "blocked"
    OUT_OF_ORDER = "out_of_order"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Host:
    id: HostId
    name: str
    zone: str
    service: str
    profile: str


HOSTS = {
    host.id: host
    for host in (
        Host(
            HostId.PORTAL,
            "Staff Portal",
            "Edge",
            "Employee web portal",
            "Publishes links to internal teams and services.",
        ),
        Host(
            HostId.REPORTS,
            "Reporting",
            "Services",
            "Report catalog",
            "Hosts sample reporting documents and access reviews.",
        ),
        Host(
            HostId.DIRECTORY,
            "Directory",
            "Services",
            "Identity catalog",
            "Maintains a fictional staff directory and role inventory.",
        ),
        Host(
            HostId.VAULT,
            "Finance Vault",
            "Restricted",
            "Finance records",
            "Represents a protected finance workspace.",
        ),
    )
}

ACTION_LABELS = {
    Action.DISCOVER: "Discover services",
    Action.INSPECT: "Inspect service",
    Action.REVIEW_EXPOSURE: "Review exposure",
    Action.CHECK_ACCESS: "Check role access",
    Action.CHANGE_CONTEXT: "Switch simulated context",
}

READ_ACTIONS = (Action.DISCOVER, Action.INSPECT)


@dataclass(frozen=True)
class Control:
    id: str
    label: str
    block_message: str


@dataclass(frozen=True)
class Step:
    action: Action
    target: HostId
    clue: str
    finding: str
    reveal: HostId | None = None
    control: str | None = None
    identity: str | None = None


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    description: str
    entry: HostId
    controls: tuple[Control, ...]
    steps: tuple[Step, ...]


ZONE_RULE = Control(
    "permissive_zone_policy",
    "Permissive zone policy",
    "The simulated zone policy blocks access to the Finance Vault.",
)

SCENARIOS = {
    scenario.id: scenario
    for scenario in (
        Scenario(
            "misplaced-report",
            "Misplaced report",
            "Follow a sample report from the staff portal to the finance boundary.",
            HostId.PORTAL,
            (
                Control(
                    "report_identity_exposure",
                    "Credential reference in a sample report",
                    "The report redacts its demo credential reference.",
                ),
                Control(
                    "broad_reporting_role",
                    "Overbroad reporting role",
                    "The reporting role is limited to its own service.",
                ),
                ZONE_RULE,
            ),
            (
                Step(
                    Action.DISCOVER,
                    HostId.PORTAL,
                    "Start at the Staff Portal to see which service it references.",
                    "The Staff Portal lists the Reporting service.",
                    reveal=HostId.REPORTS,
                ),
                Step(
                    Action.INSPECT,
                    HostId.REPORTS,
                    "Read the Reporting service profile.",
                    "The Reporting catalog includes a sample operations report.",
                ),
                Step(
                    Action.REVIEW_EXPOSURE,
                    HostId.REPORTS,
                    "Review the sample report for a demo credential reference.",
                    "The report exposes the training credential marker DEMO-REPORTING and its role reference.",
                    reveal=HostId.DIRECTORY,
                    control="report_identity_exposure",
                    identity="demo-reporting",
                ),
                Step(
                    Action.CHECK_ACCESS,
                    HostId.DIRECTORY,
                    "Use the Directory to evaluate the reporting role.",
                    "The simulated reporting role includes a Finance Vault grant.",
                    reveal=HostId.VAULT,
                    control="broad_reporting_role",
                ),
                Step(
                    Action.CHANGE_CONTEXT,
                    HostId.VAULT,
                    "Evaluate whether the role grant crosses the finance boundary.",
                    "The scenario recorded a move into the simulated Finance Vault context.",
                    control="permissive_zone_policy",
                ),
            ),
        ),
        Scenario(
            "shared-directory",
            "Shared directory export",
            "Trace a demo support identity through a shared directory export.",
            HostId.DIRECTORY,
            (
                Control(
                    "shared_identity_export",
                    "Shared identity export",
                    "The Directory export is restricted to its owner.",
                ),
                Control(
                    "broad_support_role",
                    "Overbroad support role",
                    "The support role is limited to portal maintenance.",
                ),
                ZONE_RULE,
            ),
            (
                Step(
                    Action.DISCOVER,
                    HostId.DIRECTORY,
                    "Start at the Directory and list its referenced services.",
                    "The Directory lists the Staff Portal as a support service.",
                    reveal=HostId.PORTAL,
                ),
                Step(
                    Action.INSPECT,
                    HostId.PORTAL,
                    "Read the Staff Portal profile to identify its support function.",
                    "The Staff Portal references a shared support directory export.",
                ),
                Step(
                    Action.REVIEW_EXPOSURE,
                    HostId.DIRECTORY,
                    "Review the shared export for a demo credential reference.",
                    "The export exposes the training credential marker DEMO-SUPPORT and its role reference.",
                    control="shared_identity_export",
                    identity="demo-support",
                ),
                Step(
                    Action.CHECK_ACCESS,
                    HostId.PORTAL,
                    "Evaluate the support role against the portal's resource grants.",
                    "The simulated support role includes a Finance Vault grant.",
                    reveal=HostId.VAULT,
                    control="broad_support_role",
                ),
                Step(
                    Action.CHANGE_CONTEXT,
                    HostId.VAULT,
                    "Evaluate whether the support role reaches the restricted zone.",
                    "The scenario recorded a move into the simulated Finance Vault context.",
                    control="permissive_zone_policy",
                ),
            ),
        ),
    )
}


@dataclass(frozen=True)
class State:
    role: Role
    controls: dict[str, bool]
    visible: tuple[HostId, ...]
    context: HostId
    stage: int = 0
    identity: str = "demo-employee"


@dataclass(frozen=True)
class Finding:
    outcome: Outcome
    message: str
    profile: str | None = None


class ProfileUnavailable(Exception):
    """The fixed fixture endpoint could not return its service profile."""


def allowed_actions(role: Role) -> tuple[Action, ...]:
    return READ_ACTIONS if role == Role.OBSERVER else tuple(Action)


def apply_action(
    scenario: Scenario,
    state: State,
    action: Action,
    target: HostId,
    read_profile: Callable[[HostId], str],
) -> tuple[State, Finding]:
    if action not in allowed_actions(state.role):
        return state, Finding(Outcome.DENIED, "This session role cannot use that action.")
    if target not in state.visible:
        return state, Finding(
            Outcome.DENIED, "That service is outside this session's visible inventory."
        )

    next_step = scenario.steps[state.stage] if state.stage < len(scenario.steps) else None
    matches_step = next_step is not None and (action, target) == (
        next_step.action,
        next_step.target,
    )
    if action not in READ_ACTIONS and not matches_step:
        return state, Finding(Outcome.OUT_OF_ORDER, "That action does not match the current stage.")

    profile = None
    if action == Action.INSPECT:
        try:
            profile = read_profile(target)
        except ProfileUnavailable:
            return state, Finding(
                Outcome.UNAVAILABLE, "The fixture profile is unavailable. Try again."
            )

    if state.role == Role.OBSERVER or not matches_step:
        message = f"Visible services: {', '.join(HOSTS[host].name for host in state.visible)}."
        if profile is not None:
            message = f"Read the {HOSTS[target].name} service profile."
        return state, Finding(Outcome.OBSERVED, message, profile)

    if next_step.control and not state.controls[next_step.control]:
        control = next(control for control in scenario.controls if control.id == next_step.control)
        return state, Finding(Outcome.BLOCKED, control.block_message)

    advanced = replace(
        state,
        stage=state.stage + 1,
        visible=(*state.visible, next_step.reveal) if next_step.reveal else state.visible,
        identity=next_step.identity or state.identity,
        context=target if action == Action.CHANGE_CONTEXT else state.context,
    )
    return advanced, Finding(Outcome.ADVANCED, next_step.finding, profile)
