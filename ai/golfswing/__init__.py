"""Golf swing analysis pipeline: pose extraction + rule-based diagnosis (decision 004/005).

See ai/docs/pipeline.md for the design and contracts/ for the I/O formats.
"""

PIPELINE_VERSION = "0.4.0"
POSE_SCHEMA_VERSION = "0.3.1"      # contracts/pose/pose-sequence.md
RESULT_SCHEMA_VERSION = "0.4.0"    # contracts/messages/analysis-result.schema.json
ERROR_SCHEMA_VERSION = "0.3.0"     # contracts/messages/analysis-error.schema.json
# Request messages accepted by this pipeline: major.minor while the contract is 0.x
# (analysis-request.schema.json 0.3.x; 0.2.x still had the mandatory pro reference).
SUPPORTED_REQUEST_VERSION = "0.3"

__all__ = ["PIPELINE_VERSION", "POSE_SCHEMA_VERSION", "RESULT_SCHEMA_VERSION",
           "ERROR_SCHEMA_VERSION", "SUPPORTED_REQUEST_VERSION"]
