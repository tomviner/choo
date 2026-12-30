"""Reject legacy GNU headers in the source archive before upload.

https://docs.pypi.org/archives/ — pax uses the POSIX ustar magic and version.
Check the raw headers because tarfile normalizes both formats when reading.
"""

import gzip
import sys
from pathlib import Path
from tarfile import BLOCKSIZE


def check_sdist(path: Path) -> None:
    with gzip.open(path, "rb") as stream:
        count = 0
        while True:
            header = stream.read(BLOCKSIZE)
            if header == bytes(BLOCKSIZE):
                if not count:
                    raise ValueError(f"{path}: empty archive")
                return
            if len(header) != BLOCKSIZE or header[257:265] != b"ustar\x0000":
                raise ValueError(f"{path}: expected pax/ustar header at entry {count}")
            size = int(header[124:136].rstrip(b"\x00 "), 8)
            if size < 0:
                raise ValueError(f"{path}: invalid entry size")
            stream.seek(((size + BLOCKSIZE - 1) // BLOCKSIZE) * BLOCKSIZE, 1)
            count += 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Expected exactly one .tar.gz source distribution")
    check_sdist(Path(sys.argv[1]))
