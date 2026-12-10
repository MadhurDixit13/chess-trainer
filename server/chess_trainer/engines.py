import shutil
import sys

import chess.engine

# The smallest Maia-3 model. It's quick on a CPU.
MAIA_MODEL = "maia3-5m"

# The model's version on Hugging Face. My level on Maia's scale was measured
# against these weights, and newer ones could play differently.
MAIA_REVISION = "b6559de2398d7140b985f28fd2c19fb5e47ddabe"


class EngineNotFoundError(RuntimeError):
    pass


def stockfish_path() -> str:
    path = shutil.which("stockfish")
    if path is None:
        raise EngineNotFoundError(
            "Stockfish is not on PATH. Install it with: brew install stockfish"
        )
    return path


def open_stockfish() -> chess.engine.SimpleEngine:
    return chess.engine.SimpleEngine.popen_uci(stockfish_path())


async def open_stockfish_async() -> chess.engine.UciProtocol:
    """Starts Stockfish for code that runs on the event loop, like a WebSocket."""
    _, engine = await chess.engine.popen_uci(stockfish_path())
    return engine


def open_maia(seed: int | None = None) -> chess.engine.SimpleEngine:
    command = [
        # The server's own Python, so Maia comes from the same environment.
        sys.executable,
        "-m",
        "maia3.uci",
        "--model",
        MAIA_MODEL,
        "--revision",
        MAIA_REVISION,
        # Let Maia see the moves that led here, not just the final position.
        "--use-uci-history",
        # Read only the weights make install downloaded, so startup stays offline.
        "--local-files-only",
    ]
    if seed is not None:
        # Maia seeds its random move choices once, at startup. The default is 42.
        command += ["--seed", str(seed)]
    engine = chess.engine.SimpleEngine.popen_uci(command)
    try:
        # Maia loads its model on the first ping, so a missing file fails here.
        engine.ping()
    except chess.engine.EngineTerminatedError:
        raise EngineNotFoundError(
            f"Maia could not load {MAIA_MODEL}. Its error is printed above. If the"
            " weights aren't downloaded, run: make install"
        ) from None
    return engine
