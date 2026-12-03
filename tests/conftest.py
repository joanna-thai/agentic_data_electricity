import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))


@pytest.fixture(scope="session")
def fixture_lake(tmp_path_factory) -> Path:
    """Synthetic lake + a dbt build against it. Yields the data dir."""
    import make_lake

    data = tmp_path_factory.mktemp("lake")
    make_lake.build(data)
    env = {**os.environ, "CLEANHOURS_DATA_DIR": str(data)}
    r = subprocess.run(
        [
            "dbt",
            "build",
            "--project-dir",
            "dbt",
            "--profiles-dir",
            "dbt",
            "--target-path",
            str(data / "dbt_target"),
            "--vars",
            "{index_fy: 2024}",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        pytest.fail(
            f"dbt build failed on the fixture lake:\n{r.stdout[-4000:]}\n{r.stderr[-2000:]}"
        )
    return data
