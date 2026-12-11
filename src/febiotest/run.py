import os
import subprocess
import time
from .types import Settings, Case

def run_case(settings : Settings, case: Case):
    """Run the case and return its exit code and elapsed time."""
    
    # collect the command line options
    args = list(settings.arguments)
    args += ["-i", str(case.path)]
    if (settings.task is not None):
        args += ["-task=" + settings.task]
        if (case.options is not None):
            args += [str(case.options)]
    
    # Run the case
    start = time.monotonic()
    environment = os.environ.copy()
    environment.update(settings.environment)
    result = subprocess.run(
        [settings.executable, *args],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=environment,
    )
    elapsed = time.monotonic() - start
    return result.returncode, elapsed
