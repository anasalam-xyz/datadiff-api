"""uv run python -m scripts.tamper_demo file [dataset_id] [version_no]
   uv run python -m scripts.tamper_demo entry [dataset_id] [seq]
   uv run python -m scripts.tamper_demo restore"""
import json
import sys
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import DatasetVersion, PassportEntry, VersionFile

BACKUP = Path("scripts/.tamper_backup.json")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "file"
    ds = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 2

    with SessionLocal() as db:
        if mode == "file":
            v = db.execute(select(DatasetVersion).where(
                DatasetVersion.dataset_id == ds, DatasetVersion.version_no == n)).scalar_one()
            f = db.get(VersionFile, v.id)
            BACKUP.write_text(json.dumps({"kind": "file", "version_id": v.id, "hex": f.content.hex()}))
            f.content = f.content + b"\n9999,tampered,99,1,nowhere,2024-01-01"
            db.commit()
            print(f"Tampered stored file of version {n}. Click Verify.")
        elif mode == "entry":
            e = db.execute(select(PassportEntry).where(
                PassportEntry.dataset_id == ds, PassportEntry.seq == n)).scalar_one()
            BACKUP.write_text(json.dumps({"kind": "entry", "id": e.id, "payload": e.payload}))
            e.payload = {**e.payload, "tampered": True}
            db.commit()
            print(f"Tampered passport entry {n}. Click Verify.")
        elif mode == "restore":
            b = json.loads(BACKUP.read_text())
            if b["kind"] == "file":
                db.get(VersionFile, b["version_id"]).content = bytes.fromhex(b["hex"])
            else:
                db.get(PassportEntry, b["id"]).payload = b["payload"]
            db.commit()
            print("Restored. Verify should be green again.")
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()