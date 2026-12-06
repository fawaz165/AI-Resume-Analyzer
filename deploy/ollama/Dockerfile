# Optional Ollama service for ResumeAI recommendations (e.g. a Render private service).
# Serves the Ollama API on port 11434 and pulls the configured model on first start.
# Mount a persistent disk at /root/.ollama so the model is not re-downloaded on every restart.
FROM ollama/ollama:latest

ENV OLLAMA_HOST=0.0.0.0:11434 \
    OLLAMA_MODEL=deepseek-r1:1.5b \
    OLLAMA_KEEP_ALIVE=30m

COPY start.sh /usr/local/bin/resumeai-ollama-start.sh
RUN chmod +x /usr/local/bin/resumeai-ollama-start.sh

EXPOSE 11434
ENTRYPOINT ["/bin/sh", "/usr/local/bin/resumeai-ollama-start.sh"]
