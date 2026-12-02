"""Window-less launcher used by run.ps1 and "Start with Windows"."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True  # keep the (possibly cloud-synced) project folder clean

from igrus.app import main  # noqa: E402

sys.exit(main())
