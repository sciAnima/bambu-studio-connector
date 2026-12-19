"""Entry point for Claude Desktop's config: python run_server.py (works from any folder).
The connector itself lives in bambu-studio/ (the plugin folder)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "bambu-studio"))

from bambu_connector.server import main  # noqa: E402

if __name__ == "__main__":
    main()
