"""Walker: the new_baseline spatial prompt, with v2 call recording."""
from tools.experiment_io.transport import RecordedPolicyMixin
from topics.new_baseline.policy import EvalSpatialPolicy


class RecordedWalker(RecordedPolicyMixin, EvalSpatialPolicy):
    """Same prompt and action parser as new_baseline. The planner is a separate call."""
