"""坞检台 drydock-03 测试夹具.

夹具键：``未排坞位写正式测厚``
事故面：浙甬运7（ship_id=3）未占坞位，却已有一条正式测厚 ``D-BOT-03``。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# 必须在导入 db 之前固定数据目录。
_DATA_DIR = tempfile.mkdtemp(prefix="drydock-f03-")
os.environ["DRYDOCK_DATA"] = _DATA_DIR

INCIDENT_FIXTURE_KEY = "未排坞位写正式测厚"
INCIDENT_SHIP_ID = 3
INCIDENT_SHIP_NAME = "浙甬运7"
INCIDENT_LEGACY_ZONE = "D-BOT-03"


@pytest.fixture()
def 未排坞位写正式测厚() -> dict[str, object]:
    """夹具键：未排坞位写正式测厚 — 先打出事故面。"""
    import db
    import seed

    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()
    return {
        "key": INCIDENT_FIXTURE_KEY,
        "ship_id": INCIDENT_SHIP_ID,
        "ship_name": INCIDENT_SHIP_NAME,
        "legacy_zone": INCIDENT_LEGACY_ZONE,
    }


@pytest.fixture()
def unberthed_thickness_fixture(未排坞位写正式测厚) -> dict[str, object]:
    """ASCII 别名，便于其他工具/脚本引用同一夹具。"""
    return 未排坞位写正式测厚
