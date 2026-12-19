"""Entry point of the Bambu Studio connector (MCP server over stdio). Works from any folder."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bambu_connector.server import main  # noqa: E402

if __name__ == "__main__":
    main()
