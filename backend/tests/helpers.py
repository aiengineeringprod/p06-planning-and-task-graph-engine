from app.contracts import GraphProposal, TaskSpec


def task(
    task_id: str, tool: str = "read_inventory", depends_on: list[str] | None = None, title: str = "Work item"
) -> TaskSpec:
    return TaskSpec(id=task_id, title=title, tool=tool, depends_on=depends_on or [])


def proposal(*tasks: TaskSpec) -> GraphProposal:
    return GraphProposal(tasks=list(tasks))
