"""Test bootstrap: run with nothing installed.

Stubs `dotenv` when it is missing and puts hub/ on sys.path the way server.py does,
so tests import `tools.*` exactly like the running hub does.
"""
import sys
import types
from pathlib import Path

HUB = Path(__file__).resolve().parents[1]
if str(HUB) not in sys.path:
    sys.path.insert(0, str(HUB))

try:
    import dotenv  # noqa: F401
except ImportError:
    stub = types.ModuleType("dotenv")
    stub.load_dotenv = lambda *args, **kwargs: None
    sys.modules["dotenv"] = stub
