"""Adjacency view of a validated proposal. Pure data, no I/O."""

from dataclasses import dataclass, field

from ..contracts import TaskSpec


@dataclass(frozen=True)
class TaskGraph:
    """Tasks keep the proposal's order, which makes every derived ordering deterministic."""

    tasks: dict[str, TaskSpec]
    order: tuple[str, ...]
    dependents: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @classmethod
    def from_tasks(cls, tasks: list[TaskSpec]) -> "TaskGraph":
        by_id = {task.id: task for task in tasks}
        order = tuple(task.id for task in tasks)
        children: dict[str, list[str]] = {task_id: [] for task_id in order}
        for task in tasks:
            for dependency in task.depends_on:
                children.setdefault(dependency, []).append(task.id)
        return cls(
            tasks=by_id,
            order=order,
            dependents={key: tuple(value) for key, value in children.items()},
        )

    def edges(self) -> int:
        return sum(len(task.depends_on) for task in self.tasks.values())
