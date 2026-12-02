# 6. Offline first, online by request

**Decision:** Chat, voice, memory, reminders, files and system readings never use the network. News,
prices, weather and lookup fetch when a request needs them (including when the local model judges that a
question is about current facts); each can be switched off.
**Reasons:** Privacy and reliability; earlier attempts depending on cloud services broke often.
**Trade-offs:** Answers about current events are only as good as headlines. Search words, a city or a
company name do leave the laptop, which is stated in SECURITY.md. Requests about the user's own files
are handled before any online step.
