"""OpenView: a voice and text computer helper. This file runs before every other part, in every process of it."""
import os

# onnxruntime (it runs the speech models and reads the words in pictures) sends the kind of computer, the path of the running
# program and a device number to Microsoft, unless this is set before it loads: see Privacy.md in that package. Not from here.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
