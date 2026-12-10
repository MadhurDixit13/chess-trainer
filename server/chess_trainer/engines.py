import shutil
import sys

import chess.engine

# The smallest Maia-3 model. It's quick on a CPU.
MAIA_MODEL = "maia3-5m"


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


def open_maia(
    model: str = MAIA_MODEL, seed: int | None = None
) -> chess.engine.SimpleEngine:
    command = [
        # The server's own Python, so Maia comes from the same environment.
        sys.executable,
        "-m",
        "maia3.uci",
        "--model",
        model,
        # Let Maia see the moves that led here, not just the final position.
        "--use-uci-history",
        # Read only the weights make install downloaded. This keeps startup offline
        # and stops a newly uploaded model from replacing the one we calibrated.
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
            f"Maia could not load {model}. Its error is printed above. If the"
            f" weights aren't downloaded, run: uv run maia3-cache --model {model}"
        ) from None
    return engine
