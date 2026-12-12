import os
import subprocess
import time
from .types import Settings, Case


def _command(settings: Settings, case: Case):
    args = list(settings.arguments)
    args += ["-i", str(case.path)]
    if (settings.task is not None):
        args += ["-task=" + settings.task]
        if (case.options is not None):
            args += [str(case.options)]
    
    return [settings.executable, *args]

def start_case(settings: Settings, case: Case):
    """Start a case and return its process and start time."""
    start = time.monotonic()
    environment = os.environ.copy()
    environment.update(settings.environment)
    process = subprocess.Popen(
        _command(settings, case), stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, env=environment,
    )
    return process, start
