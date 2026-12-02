# 4. SQLite for local data

**Decision:** One SQLite file for history, memories, reminders, permissions and activity.
**Alternatives:** JSON files; a database server.
**Reasons:** Built into Python, transactional, no service, easy to delete.
**Trade-offs:** Not encrypted. Two classes open the file. The schema is versioned (`igrus/memory/schema.py`): a
column change needs a new numbered migration step, and a database written by a newer version is refused.
