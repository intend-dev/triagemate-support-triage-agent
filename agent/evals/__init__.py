"""The eval dimensions and methods: the four dimensions (task completion,
quality, tool use, cost) and the three methods (final answer, single step,
full trajectory) that the scorer and the eval command are labeled with."""

DIMENSIONS: tuple[str, ...] = ("task_completion", "quality", "tool_use", "cost")
METHODS: tuple[str, ...] = ("final_answer", "single_step", "full_trajectory")
