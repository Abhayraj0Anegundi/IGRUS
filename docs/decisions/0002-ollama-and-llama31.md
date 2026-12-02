# 2. Ollama with Llama 3.1 8B

**Decision:** A local Ollama server, llama3.1:8b (quantised), 4096-token context.
**Alternatives:** llama.cpp embedded; a cloud API; smaller models (phi3, tinyllama).
**Reasons:** Private and offline; a separate process; simple local HTTP with streaming and JSON-schema
output; the model was already installed and fits 8 GB of graphics memory (5.3 GB).
**Trade-offs:** Weaker reasoning than large hosted models; shares graphics memory with recognition; an
old NVIDIA driver once forced slow CPU mode, hence the automatic fallback.
