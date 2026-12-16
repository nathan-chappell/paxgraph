"""Standard worker profiles. The planner and launchers use the same registry."""

from dataclasses import dataclass
from typing import Literal

from .backlog import Backlog
from .graph import Graph, Stage
from .library import Library

Name = Literal["investigate", "design", "implement", "test", "review", "complete"]
Node = Stage[Name]
implementation = Graph[Name](
    initial="investigate",
    stages={
        "investigate": Node(
            instructions="Inspect the task and code. Skip design for trivial changes.",
            transitions=("design", "implement"),
        ),
        "design": Node(
            instructions="Record the plan in context. Revisit unknowns as needed.",
            transitions=("investigate", "implement"),
        ),
        "implement": Node(
            instructions="Make the changes and checkpoint relevant paths.",
            transitions=("design", "test"),
        ),
        "test": Node(
            instructions="Run checks and save evidence. Return to implementation on failure.",
            transitions=("implement", "review"),
        ),
        "review": Node(
            instructions="Review the diff and acceptance criteria. Fix defects or complete.",
            transitions=("implement", "complete"),
        ),
        "complete": Node(
            instructions="Report the changes, tests and remaining limitations."
        ),
    },
)


def stage(instructions: str, *destinations: str) -> Stage[str]:
    return Stage[str](instructions=instructions, transitions=destinations)


debugging = Graph[str](
    initial="reproduce",
    stages={
        "reproduce": stage(
            "Record the smallest failing case, actual and expected behavior. If evidence is insufficient, request the missing input.",
            "isolate",
            "needs_input",
        ),
        "isolate": stage(
            "Rank competing causes. Pick a discriminating check and predict its outcome before running it.",
            "probe",
            "reproduce",
        ),
        "probe": stage(
            "Record observations. If the hypothesis fails, discard it and try another. Fix only a demonstrated cause.",
            "isolate",
            "repair",
            "needs_input",
        ),
        "repair": stage(
            "Add a regression test that fails first. Apply the smallest repair.",
            "verify",
        ),
        "verify": stage(
            "Replay the original case and regression test. Return to isolation if the diagnosis was wrong.",
            "repair",
            "isolate",
            "fixed",
        ),
        "fixed": stage("Summarize cause, patch, commands and observed results."),
        "needs_input": stage(
            "Report the missing evidence and a precise reproduction request. Mark the outcome unresolved."
        ),
    },
)

review = Graph[str](
    initial="scope",
    stages={
        "scope": stage(
            "Identify the change, acceptance criteria and strongest possible failure modes. Check whether a diff is available.",
            "inspect",
            "insufficient",
        ),
        "inspect": stage(
            "Trace affected callers, persistence and error paths. Record concrete candidate findings with file locations.",
            "challenge",
            "insufficient",
        ),
        "challenge": stage(
            "Try to disprove each finding with a counterexample or existing guard. Reinspect uncertainty. Remove unsupported claims.",
            "inspect",
            "changes_requested",
            "clear",
        ),
        "changes_requested": stage(
            "Report confirmed regressions in severity order, a reproducer and a targeted fix for each."
        ),
        "clear": stage(
            "Report review scope, checks performed and untested risks. Do not claim tests ran without evidence."
        ),
        "insufficient": stage("Name the missing diff or context. Withhold a verdict."),
    },
)

experiment = Graph[str](
    initial="hypothesis",
    stages={
        "hypothesis": stage(
            "State a falsifiable prediction. Freeze the metric, preferred direction and minimum practical gain before reading results.",
            "protocol",
        ),
        "protocol": stage(
            "Specify paired inputs, controls and stopping rule. Keep warmup and measurement separate.",
            "measure",
            "hypothesis",
        ),
        "measure": stage(
            "Save paired baseline and candidate measurements with units and provenance. Never simulate observations.",
            "compare",
            "inconclusive",
        ),
        "compare": stage(
            "Call compare_pairs. Compare median paired change with the threshold. Check spread and order effects.",
            "challenge",
            "inconclusive",
        ),
        "challenge": stage(
            "Look for confounders. Repeat under the same protocol if necessary. Report insufficient evidence if the budget is spent.",
            "measure",
            "conclude",
            "inconclusive",
        ),
        "conclude": stage(
            "Give the decision, sample count, effect size, uncertainty and reproducibility details."
        ),
        "inconclusive": stage(
            "Report what was missing or confounded and the cheapest decisive next measurement."
        ),
    },
)

research = Graph[str](
    initial="question",
    stages={
        "question": stage(
            "Define a decision and two rival explanations. Identify what would change your mind.",
            "evidence",
        ),
        "evidence": stage(
            "Use supplied evidence and referenced Backlog tasks. Record sources, dates, claims and reliability. Separate observation from inference.",
            "synthesize",
            "gaps",
        ),
        "synthesize": stage(
            "Map the strongest support and contradictions for each explanation. Propose a provisional answer.",
            "red_team",
        ),
        "red_team": stage(
            "Argue for the rival explanation. Check independence of sources. Return for specific missing evidence or qualify the conclusion.",
            "evidence",
            "brief",
            "gaps",
        ),
        "brief": stage(
            "Give the decision, confidence, strongest objection and citations to the supplied evidence."
        ),
        "gaps": stage(
            "Explain why the available material cannot settle this. Ask for the smallest missing piece."
        ),
    },
)

design = Graph[str](
    initial="scope",
    stages={
        "scope": stage(
            "Identify the operator, intended result, failure outcomes, available tools and what a fresh worker must recover. Inspect similar graphs first.",
            "draft",
        ),
        "draft": stage(
            "Call draft_graph with a small graph. Use stages for decisions and handoffs. Put branch criteria, evidence and retry limits in instructions. The tool checkpoints the draft and returns its ID.",
            "exercise",
            "scope",
        ),
        "exercise": stage(
            "Call trace_graph on a successful path and any failure or rework path. Check each outcome and the restart point. If a draft was lost, rebuild it from context.",
            "draft",
            "publish",
        ),
        "publish": stage(
            "Call publish_graph for the tested draft. Verify the returned ID. Rebuild and exercise again if the draft was lost.",
            "draft",
            "ready",
        ),
        "ready": stage(
            "Return the exact workflow ID, purpose, tested paths, limitations and a separate task example for the planner."
        ),
    },
)


@dataclass(frozen=True)
class Profile:
    workflow: str
    description: str
    graph: Graph
    capability: Literal[
        "coding", "review", "statistics", "evidence", "builder", "workflow"
    ]


CATALOGUE = {
    "implementer": Profile(
        "implementation/v1", "Implement and test a change.", implementation, "coding"
    ),
    "debugger": Profile(
        "debugging/v1", "Isolate and repair a reproducible defect.", debugging, "coding"
    ),
    "reviewer": Profile(
        "review/v1",
        "Review a diff and challenge possible regressions without editing code.",
        review,
        "review",
    ),
    "experimenter": Profile(
        "experiment/v1",
        "Design a paired comparison and analyze supplied observations.",
        experiment,
        "statistics",
    ),
    "researcher": Profile(
        "research/v1",
        "Evaluate rival explanations using supplied evidence and related tasks.",
        research,
        "evidence",
    ),
    "graph_builder": Profile(
        "graph_design/v1",
        "Design, test and publish a reusable workflow for a separate task.",
        design,
        "builder",
    ),
}


def worker_for(workflow: str) -> str:
    return next((k for k, v in CATALOGUE.items() if v.workflow == workflow), workflow)


def resolve(
    store: Backlog, worker: str | None, task_id: str | None
) -> tuple[str, Profile]:
    """Recover the pinned version and reject accidental profile changes before inference."""
    last = store.latest(store.read(task_id.upper())) if task_id else None
    if not worker:
        worker = "implementer" if not last else worker_for(last.workflow)
    if worker in CATALOGUE:
        name, profile = worker, CATALOGUE[worker]
    else:
        graph = Library(store.root).load(worker)
        name, profile = (
            "graph_runner",
            Profile(
                worker, "Follow this project's published workflow.", graph, "workflow"
            ),
        )
    if last and last.workflow != profile.workflow:
        raise ValueError(f"{task_id} already uses {last.workflow}")
    return name, profile
