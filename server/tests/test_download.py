import gzip
from pathlib import Path

import httpx2
import pytest

from scripts.download import download


def test_download_writes_the_file_only_when_complete(tmp_path: Path) -> None:
    path = tmp_path / "data" / "file.zst"
    http_client = httpx2.Client(
        transport=httpx2.MockTransport(
            lambda request: httpx2.Response(200, content=b"puzzle bytes")
        )
    )

    download(http_client, "https://example.com/file.zst", path)

    assert path.read_bytes() == b"puzzle bytes"
    assert not path.with_name("file.zst.part").exists()


def test_a_failed_download_leaves_nothing_behind(tmp_path: Path) -> None:
    path = tmp_path / "file.zst"
    http_client = httpx2.Client(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(503))
    )

    with pytest.raises(httpx2.HTTPStatusError):
        download(http_client, "https://example.com/file.zst", path)

    assert not path.exists()
    assert not path.with_name("file.zst.part").exists()


def test_a_gzipped_download_is_saved_unzipped_and_ends_at_100_percent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = b"eco\tname\tpgn\n" * 1000
    compressed = gzip.compress(text)
    path = tmp_path / "a.tsv"
    http_client = httpx2.Client(
        transport=httpx2.MockTransport(
            lambda request: httpx2.Response(
                200,
                headers={
                    "Content-Encoding": "gzip",
                    "Content-Length": str(len(compressed)),
                },
                # Like a network reply. With content= the body is read up
                # front, so the download never counts any bytes.
                stream=httpx2.ByteStream(compressed),
            )
        )
    )

    download(http_client, "https://example.com/a.tsv", path)

    assert path.read_bytes() == text
    assert capsys.readouterr().out.strip() == "Downloading a.tsv: 100%"
