"""Load a service in-process with a throwaway database."""
import importlib.util
import os
import uuid
from pathlib import Path

SERVICES = Path(__file__).resolve().parents[1]


def load_service(name: str, tmp_path: Path):
    os.environ["DB_PATH"] = str(tmp_path / f"{name}.db")
    spec = importlib.util.spec_from_file_location(f"{name}_{uuid.uuid4().hex}", SERVICES / name / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
