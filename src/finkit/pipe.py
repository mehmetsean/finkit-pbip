"""Closed pipe."""

import os
import sys
from collections.abc import Callable


def guarded(run: Callable[[], int]) -> int:
    try:
        try:
            code = run()
        finally:
            if sys.stdout is not None:
                sys.stdout.flush()
    except BrokenPipeError:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 1
    return code
