from typing import Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Stage[Name: str](Record):
    instructions: str
    transitions: tuple[Name, ...] = ()


class GraphState[Name: str](Record):
    stage: Name
    context: dict[str, JsonValue] = Field(default_factory=dict)
    revision: int = Field(default=0, ge=0)


class Graph[Name: str](Record):
    initial: Name
    stages: dict[Name, Stage[Name]]

    @model_validator(mode="after")
    def topology(self) -> Self:
        if self.initial not in self.stages:
            raise ValueError(f"Unknown initial stage {self.initial}")
        for name, stage in self.stages.items():
            missing = set(stage.transitions).difference(self.stages)
            if missing:
                raise ValueError(f"{name} has missing destinations {missing}")
            if len(set(stage.transitions)) != len(stage.transitions):
                raise ValueError(f"Repeated destination at {name}")
        return self

    def start(self) -> GraphState[Name]:
        return GraphState(stage=self.initial)

    def advance(self, state: GraphState[Name], stage: Name) -> GraphState[Name]:
        if stage not in self.stages[state.stage].transitions:
            raise ValueError(f"Invalid transition {state.stage} -> {stage}")
        return GraphState(
            stage=stage, context=state.context, revision=state.revision + 1
        )

    def update(
        self,
        state: GraphState[Name],
        updates: dict[str, JsonValue],
        remove: tuple[str, ...] = (),
    ) -> GraphState[Name]:
        if set(remove).intersection(updates):
            raise ValueError("A key cannot be updated and removed together")
        context = state.context | updates
        for key in remove:
            context.pop(key, None)
        return GraphState(
            stage=state.stage, context=context, revision=state.revision + 1
        )
