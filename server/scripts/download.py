"""Download a file without ever leaving a half-written copy under its real name."""

from pathlib import Path

import httpx2


def download(client: httpx2.Client, url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    try:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            # Content-Length counts bytes on the wire, which may be gzipped.
            # iter_bytes unzips, so progress counts the bytes received instead.
            size = int(response.headers.get("Content-Length", 0))
            with partial.open("wb") as file:
                for chunk in response.iter_bytes(chunk_size=1 << 20):
                    file.write(chunk)
                    if size:
                        progress = response.num_bytes_downloaded / size
                        print(f"\rDownloading {path.name}: {progress:.0%}", end="")
        print()
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    # Only a complete download gets the real name.
    partial.replace(path)
