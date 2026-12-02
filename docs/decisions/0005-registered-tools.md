# 5. Registered tools instead of commands

**Decision:** The model may only select and fill in; fixed functions do the work through a registry.
**Alternatives:** Let the model write shell or Python; an agent framework.
**Reasons:** Model output is unreliable and can be influenced by text it reads. A small registry is easy
to explain and test; a framework would hide the part worth understanding.
**Trade-offs:** Each ability must be written by hand. Open-ended requests are limited to a plan the user approves, built
from a fixed list of actions (`igrus/core/planner.py`).
