#!/bin/sh
# Start the Ollama server, wait until it answers, make sure the model is present, then keep serving.
set -eu

ollama serve &
server_pid=$!

attempts=0
until ollama list >/dev/null 2>&1; do
  attempts=$((attempts + 1))
  if [ "$attempts" -gt 60 ]; then
    echo "Ollama did not become ready in time" >&2
    exit 1
  fi
  sleep 1
done

model="${OLLAMA_MODEL:-deepseek-r1:1.5b}"
if ! ollama show "$model" >/dev/null 2>&1; then
  echo "Pulling $model ..."
  ollama pull "$model"
fi

wait "$server_pid"
