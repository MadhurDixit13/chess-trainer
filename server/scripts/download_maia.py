"""Download Maia's weights at the version the app plays with.

Run it with: make install
"""

import subprocess
import sys

from chess_trainer.engines import MAIA_MODEL, MAIA_REVISION


def main() -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "maia3.cache",
            "--model",
            MAIA_MODEL,
            "--revision",
            MAIA_REVISION,
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
