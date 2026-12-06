import asyncio
import os
import subprocess
import sys
from pathlib import Path

from app.config import Settings
from app.jobs import WarmModel
from app.storage import Storage


def test_data_lock_blocks_another_process_and_releases_on_close(tmp_path: Path) -> None:
    command = [
        sys.executable, "-c",
        (
            "import sys; from pathlib import Path; from app.config import Settings; "
            "from app.storage import Storage; Storage(Settings(data=Path(sys.argv[1]))).close()"
        ),
        str(tmp_path),
    ]
    backend = Path(__file__).resolve().parents[1]
    storage = Storage(Settings(data=tmp_path))
    try:
        blocked = subprocess.run(command, check=False, cwd=backend, capture_output=True, timeout=15)
        assert blocked.returncode != 0
        assert b"Another backend process owns this data directory" in blocked.stderr
    finally:
        storage.close()
    reopened = subprocess.run(command, check=False, cwd=backend, capture_output=True, timeout=15)
    assert reopened.returncode == 0, reopened.stderr.decode(errors="replace")


def test_warm_worker_uses_native_python_pipes_and_stops() -> None:
    async def exercise_worker() -> None:
        model = WarmModel()
        program = 'import sys; print(\'{"ready": true}\', flush=True); sys.stdin.readline(); print(\'{"ok": true}\', flush=True); sys.stdin.read()'
        try:
            result = await model.reconstruct((sys.executable, "-c", program), dict(os.environ), {})
            assert result == {"ok": True}
            child = model.process
            assert child is not None and child.returncode is None
        finally:
            await model.stop()
        assert child.returncode is not None and model.process is None

    asyncio.run(asyncio.wait_for(exercise_worker(), timeout=15))
