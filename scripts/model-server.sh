#!/bin/bash
# Local model server for OpenView, as a user service on its own port.
#   scripts/model-server.sh start|stop|status
# LLAMA_ARG_CACHE_RAM: llama.cpp keeps old prompts in up to 8 GB of system RAM by default;
# on a 16 GB machine that pushes the desktop into swap. 256 MB is enough for one agent.
set -eu
case "${1:-start}" in
  start)
    systemctl --user is-active -q tandem-ollama && { echo "already running"; exit 0; }
    systemd-run --user --unit tandem-ollama --nice=10 \
      -E OLLAMA_HOST=127.0.0.1:11436 -E OLLAMA_MODELS="${TANDEM_OLLAMA_MODELS:-$HOME/.ollama/models}" \
      -E OLLAMA_KEEP_ALIVE=10m -E OLLAMA_CONTEXT_LENGTH=12288 -E OLLAMA_FLASH_ATTENTION=1 \
      -E OLLAMA_KV_CACHE_TYPE=q8_0 -E OLLAMA_NUM_PARALLEL=1 \
      -E LLAMA_ARG_CACHE_RAM=256 -E LLAMA_ARG_CTX_CHECKPOINTS=4 \
      "$(command -v ollama)" serve ;;
  stop) systemctl --user stop tandem-ollama ;;
  status) systemctl --user status tandem-ollama --no-pager | head -5 ;;
  *) echo "start|stop|status"; exit 2 ;;
esac
