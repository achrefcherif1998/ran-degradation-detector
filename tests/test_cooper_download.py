"""The COOPER download script: fixed revision, checked files, nothing overwritten."""
import hashlib
from pathlib import Path

import pytest

from ran_eval import cooper_download as download

FILES = {"dataset/train_data.csv": b"a,b\n1,2\n", "metadata/topology.csv": b"c\n3\n"}
SUMS = {name: hashlib.sha256(data).hexdigest() for name, data in FILES.items()}


def test_the_committed_checksums_are_those_of_the_protocol() -> None:
    text = Path("docs/M8_PROTOCOL.md").read_text(encoding="utf-8")
    sums = download.checksums()
    assert len(sums) == 6
    for name, digest in sums.items():
        assert f"| `{name}` | `{digest}` |" in text
    assert download.REVISION in text


def test_files_are_fetched_from_the_fixed_revision_and_written(tmp_path: Path) -> None:
    urls = []

    def fetch(url: str) -> bytes:
        urls.append(url)
        return FILES[url.split(f"/resolve/{download.REVISION}/")[1]]

    download.download(tmp_path, sums=SUMS, fetch=fetch)
    assert {name: (tmp_path / name).read_bytes() for name in FILES} == FILES
    assert all(u.startswith("https://huggingface.co/datasets/CelfAI/COOPER/resolve/") for u in urls)


def test_a_wrong_file_stops_the_download_and_is_not_written(tmp_path: Path) -> None:
    with pytest.raises(download.ChecksumError, match="train_data"):
        download.download(tmp_path, sums=SUMS, fetch=lambda url: b"something else")
    assert not (tmp_path / "dataset" / "train_data.csv").exists()


def test_a_file_already_there_is_kept_if_right_and_refused_if_not(tmp_path: Path) -> None:
    download.download(tmp_path, sums=SUMS, fetch=lambda url: FILES[url.split(f"{download.REVISION}/")[1]])

    def never(url: str) -> bytes:
        raise AssertionError("no second fetch")

    download.download(tmp_path, sums=SUMS, fetch=never)
    (tmp_path / "metadata" / "topology.csv").write_bytes(b"edited")
    with pytest.raises(download.ChecksumError, match="topology"):
        download.download(tmp_path, sums=SUMS, fetch=never)
    assert (tmp_path / "metadata" / "topology.csv").read_bytes() == b"edited"


def test_the_data_is_not_tracked_by_git() -> None:
    assert download.DEFAULT_TARGET.parts[0] == "results"
    assert "results/" in Path(".gitignore").read_text(encoding="utf-8").split()
