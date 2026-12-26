"""Print a config fragment without modifying any agent settings."""

import json
import sys
from pathlib import Path

print(
    json.dumps(
        {
            "mcpServers": {
                "toki": {
                    "command": sys.executable,
                    "args": [
                        str(
                            Path(__file__).resolve().parents[1] / "bridge" / "server.py"
                        )
                    ],
                }
            }
        },
        ensure_ascii=False,
        indent=2,
    )
)
