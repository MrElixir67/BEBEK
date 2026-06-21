import sys
import warnings

warnings.filterwarnings("ignore", message="The garbage collector is trying to clean up non-checked-in connection")
warnings.filterwarnings("ignore", category=ResourceWarning, message=".*unclosed.*")

# Suppress aiosqlite GC warnings that bypass warnings module (C-level stderr prints)
_real_stderr = sys.stderr

class _FilteredStderr:
    encoding = getattr(_real_stderr, "encoding", "utf-8")
    errors = getattr(_real_stderr, "errors", "replace")
    newlines = getattr(_real_stderr, "newlines", None)

    def write(self, msg):
        if "garbage collector" not in str(msg) or "non-checked-in connection" not in str(msg):
            _real_stderr.write(msg)

    def flush(self):
        _real_stderr.flush()

    def isatty(self):
        return _real_stderr.isatty()

    def fileno(self):
        return _real_stderr.fileno()

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(_real_stderr, name)

sys.stderr = _FilteredStderr()

from engine.cli import app

app()
