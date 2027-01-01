"""Write docs/trajectory.v1.schema.json from the models. Run after an agreed schema change."""

import json

from test_schema import SCHEMA_FILE

from trajcheck import Trajectory

SCHEMA_FILE.write_text(
    json.dumps(Trajectory.model_json_schema(), indent=2, ensure_ascii=False) + "\n",
    encoding="utf-8",
)
