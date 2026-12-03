"""Kahn-style layering. Layer 0 has no dependencies; a task sits one layer below its deepest parent.

Returns the layers plus any ids left over, which are members of a cycle (or depend on one).
"""

from collections.abc import Sequence

from ..contracts import TaskSpec


def compute_layers(tasks: Sequence[TaskSpec]) -> tuple[list[list[str]], set[str]]:
    known = {task.id for task in tasks}
    remaining = {task.id: {dep for dep in task.depends_on if dep in known and dep != task.id} for task in tasks}
    order = [task.id for task in tasks]
    placed: set[str] = set()
    layers: list[list[str]] = []
    while True:
        layer = [task_id for task_id in order if task_id not in placed and remaining[task_id] <= placed]
        if not layer:
            break
        layers.append(layer)
        placed.update(layer)
    leftover = {task_id for task_id in order if task_id not in placed}
    return layers, leftover


def layer_of(tasks: Sequence[TaskSpec]) -> dict[str, int]:
    layers, _ = compute_layers(tasks)
    return {task_id: index for index, layer in enumerate(layers) for task_id in layer}
