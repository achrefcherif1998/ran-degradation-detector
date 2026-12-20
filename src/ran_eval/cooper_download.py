"""Download COOPER (arm C, docs/M8_PROTOCOL.md) at a fixed revision and check every file.

    python -m ran_eval.cooper_download

The data is research only until its authors settle the licence. It goes to results/cooper, which git
ignores; it is never committed or redistributed.
"""
import hashlib
import urllib.request
from pathlib import Path
from typing import Callable, Dict, Mapping, Optional

REVISION = "f4c05ebb6a6c94fdc8cd3ba908fd2acf6d086901"
BASE_URL = "https://huggingface.co/datasets/CelfAI/COOPER/resolve"
CHECKSUMS = Path("config/cooper_sha256.txt")
DEFAULT_TARGET = Path("results/cooper")


class ChecksumError(RuntimeError):
    pass


def checksums(path: Path = CHECKSUMS) -> Dict[str, str]:
    """File name -> SHA-256, from lines of `digest  name`."""
    lines = [line.split() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {name: digest for digest, name in lines}


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310 (fixed https URL)
        return bytes(response.read())


def verify(directory: Path, sums: Optional[Mapping[str, str]] = None) -> None:
    for name, expected in (sums or checksums()).items():
        path = Path(directory) / name
        if not path.exists():
            raise ChecksumError(f"{path} is missing")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ChecksumError(f"{path} does not match its checksum")


def download(
    target: Path = DEFAULT_TARGET, *, sums: Optional[Mapping[str, str]] = None,
    fetch: Callable[[str], bytes] = _fetch,
) -> None:
    """Fetch every listed file that is not there yet. A file that differs stops the download."""
    wanted = sums or checksums()
    for name, expected in wanted.items():
        path = Path(target) / name
        data = path.read_bytes() if path.exists() else fetch(f"{BASE_URL}/{REVISION}/{name}")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ChecksumError(f"{name} does not match its checksum; nothing was overwritten")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def main() -> None:
    download()
    print(f"6 files at revision {REVISION[:7]} checked in {DEFAULT_TARGET}")


if __name__ == "__main__":
    main()
