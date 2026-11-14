"""Same spatial prompt and parser; record the actual request/response transport."""
from tools.experiment_io.transport import RecordedPolicyMixin
from topics.new_baseline.policy import EvalSpatialPolicy


class RecordedSpatialPolicy(RecordedPolicyMixin, EvalSpatialPolicy):
    pass
