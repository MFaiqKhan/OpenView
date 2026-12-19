#!/bin/bash
# Start OpenView on this desktop with the free cloud model. Programs that are open now stay hidden from the model.
#   scripts/start.sh            speak: "OpenView, open Chrome"
#   scripts/start.sh --typed    type the tasks in this terminal instead
#   scripts/start.sh --mic NAME another microphone (names: pactl list short sources)
#   scripts/start.sh --my-browser        use your own Chrome without asking first
#   scripts/start.sh --separate-browser  always use a separate, empty Chrome
# Close it with the X on the panel, or Ctrl+C here.
cd "$(dirname "$0")/.." || exit 1
exec .venv/bin/python -m tandem.cli start --mode drive --model deepseek \
  --api-model "${TANDEM_API_MODEL:-deepseek-v4.1-flash-1214-free}" --hide-open-windows "$@"
