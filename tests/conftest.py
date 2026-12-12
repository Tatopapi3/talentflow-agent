import os
import sys
from pathlib import Path

# Importing agent builds a model client at import time. A dummy key keeps the
# offline suite from ever needing (or spending) a real one.
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-ant-offline-test-key")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
