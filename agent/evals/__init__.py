"""The eval dimensions and methods: the four dimensions (task completion,
quality, tool use, cost) and the three methods (final answer, single step,
full trajectory). ``tool_use`` covers tool interaction. ``cost`` is narrowed to
spend and step count. The scorer reports no time or failure rate."""

DIMENSIONS: tuple[str, ...] = ("task_completion", "quality", "tool_use", "cost")
METHODS: tuple[str, ...] = ("final_answer", "single_step", "full_trajectory")
