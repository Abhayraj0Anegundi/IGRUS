"""What counts as agreeing, and for how long a question stays open.

Every part of IGRUS that asks before acting uses these. A question is answered by the very next
request or dropped, and it expires after TTL seconds.
"""

from __future__ import annotations

import re
import time

TTL = 60.0

# Enough for ordinary actions.
YES = re.compile(r"^\W*(?:yes|yeah|yep|confirm|go ahead|do it)(?:[, ]+(?:please|do it|confirm|go ahead))?[.! ]*$", re.I)
# Needed for anything that deletes, sends or switches the laptop off.
CLEAR_YES = re.compile(r"^\W*(?:yes|confirm)(?:[, ]+(?:please|do it|confirm|go ahead))?[.! ]*$", re.I)
# Said by habit, or overheard: never enough on its own.
CASUAL = re.compile(r"^\W*(?:ok|okay|k|sure|alright|all right)[.! ]*$", re.I)


def expired(asked_at: float) -> bool:
    return time.monotonic() - asked_at > TTL
