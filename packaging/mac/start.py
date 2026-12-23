"""What OpenView.app runs. Without words (a double click) it is the app; its own other windows are started with a word, like `openview settings`."""
import sys

from tandem.cli import main

main([a for a in sys.argv[1:] if not a.startswith("-psn")] or ["app"])
