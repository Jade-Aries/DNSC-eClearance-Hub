import atexit
import os
import shutil
import tempfile
from pathlib import Path

if not os.getenv("SQLITE_DATABASE_PATH"):
    _repo_root = Path(__file__).resolve().parent.parent
    _live_db = _repo_root / "docufiles" / "DNSC_eClearance_Hub.sqlite3"
    if _live_db.exists():
        _tmp_dir = tempfile.mkdtemp(prefix="dnsc_test_db_")
        _tmp_db = Path(_tmp_dir) / "DNSC_eClearance_Hub.sqlite3"
        shutil.copyfile(_live_db, _tmp_db)
        os.environ["SQLITE_DATABASE_PATH"] = str(_tmp_db)
        atexit.register(shutil.rmtree, _tmp_dir, True)
