from pathlib import Path

from app.core.config import get_settings


class LocalStorage:
    def __init__(self):
        self.root: Path = get_settings().storage_dir

    def path_for(self, dataset_id: int, version_no: int, filename: str) -> Path:
        p = self.root / str(dataset_id) / f"v{version_no}" / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        return p


storage = LocalStorage()