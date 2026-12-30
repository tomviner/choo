import io
import tarfile
from runpy import run_path

import pytest


check_sdist = run_path("scripts/check_sdist.py")["check_sdist"]


@pytest.mark.parametrize("fmt", [tarfile.GNU_FORMAT, tarfile.PAX_FORMAT])
def test_archive_headers(tmp_path, fmt):
    path = tmp_path / "dist.tar.gz"
    with tarfile.open(path, "w:gz", format=fmt) as archive:
        for name in ["PKG-INFO", "nested/" + "x" * 110]:
            member = tarfile.TarInfo(name)
            member.size = 513
            archive.addfile(member, io.BytesIO(b"a" * member.size))
    if fmt == tarfile.GNU_FORMAT:
        with pytest.raises(ValueError, match="pax"):
            check_sdist(path)
    else:
        check_sdist(path)
