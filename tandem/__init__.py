"""OpenView: a voice and text computer helper. This file runs before every other part, in every process of it."""
import os
import sys

# onnxruntime (it runs the speech models and reads the words in pictures) sends the kind of computer, the path of the running
# program and a device number to Microsoft, unless this is set before it loads: see Privacy.md in that package. Not from here.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")


def trust():
    """Python from python.org on a Mac, and an app made on another Mac, know no certificate authority: every https address looks
    forged, and nothing connects. Then the list that comes with OpenView is used. A list that is there is never replaced."""
    import ssl
    p = ssl.get_default_verify_paths()
    if p.cafile or p.capath and any(os.scandir(p.capath)):
        return
    try:
        import certifi
    except ImportError:
        return
    os.environ["SSL_CERT_FILE"] = certifi.where()


if sys.platform == "darwin":
    trust()
