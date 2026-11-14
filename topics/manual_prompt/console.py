"""Send native Habitat chatter and Python diagnostics to a log, keeping concise terminal messages."""
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import sys
import uuid


class RunConsole:
    def __init__(self, output, verbose=False):
        self.verbose = verbose
        self.log_path = Path(output)/"logs"/(datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+uuid.uuid4().hex[:8]+".log")
        self.terminal_fd = os.dup(1)

    def say(self, message):
        os.write(self.terminal_fd,(str(message)+"\n").encode("utf-8"))

    @contextmanager
    def capture(self):
        if self.verbose:
            yield
            return
        self.log_path.parent.mkdir(parents=True,exist_ok=True)
        sys.stdout.flush();sys.stderr.flush()
        saved=[os.dup(1),os.dup(2)]
        try:
            with self.log_path.open('ab',buffering=0) as stream:
                os.dup2(stream.fileno(),1);os.dup2(stream.fileno(),2)
                yield
                sys.stdout.flush();sys.stderr.flush()
        finally:
            sys.stdout.flush();sys.stderr.flush()
            for fd,original in zip((1,2),saved):os.dup2(original,fd);os.close(original)

    def close(self):
        os.close(self.terminal_fd)
