"""The time, as a dependency, so tests can set it."""

import time
from typing import Annotated

from fastapi import Depends


def get_now() -> int:
    return int(time.time())


# Unix seconds. Tests set it to move through the days.
Now = Annotated[int, Depends(get_now)]
