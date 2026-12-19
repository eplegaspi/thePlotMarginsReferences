"""Run the extract-narration workflow on INBOX.md."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
import workflow

if __name__ == "__main__":
    raise SystemExit(workflow.main(analysis=False))
