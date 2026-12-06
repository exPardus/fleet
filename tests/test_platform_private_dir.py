import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bin"))

import fleet_platform  # noqa: E402

posix = fleet_platform._PosixPlatform()


def _info(mode):
    return SimpleNamespace(st_uid=os.getuid(), st_mode=stat.S_IFDIR | mode)


def test_plain_0700_dir_is_private():
    assert posix.dir_is_owner_private(_info(0o700))


@pytest.mark.parametrize("extra", [stat.S_ISUID, stat.S_ISGID, stat.S_ISVTX])
def test_special_bits_do_not_count_as_private(extra):
    assert not posix.dir_is_owner_private(_info(0o700 | extra))


def test_other_owner_is_not_private():
    info = _info(0o700)
    info.st_uid = os.getuid() + 1
    assert not posix.dir_is_owner_private(info)
