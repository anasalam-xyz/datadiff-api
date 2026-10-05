from pathlib import Path

import pandas as pd
import io
from app.core.errors import IngestError

ALLOWED_EXT = {".csv", ".json", ".jsonl"}


def load_dataframe_bytes(content: bytes, ext: str) -> pd.DataFrame:
    ext = ext.lower()
    try:
        buf = io.BytesIO(content)
        if ext == ".csv":
            df = pd.read_csv(buf)
        elif ext == ".jsonl":
            df = pd.read_json(buf, lines=True)
        elif ext == ".json":
            df = pd.read_json(buf)
        else:
            raise IngestError(f"Unsupported file type '{ext}'. Use CSV, JSON or JSONL.")
    except IngestError:
        raise
    except Exception as e:
        raise IngestError(f"Could not parse file: {e}") from e
    df.columns = [str(c) for c in df.columns]
    return df


def load_dataframe(path: str | Path) -> pd.DataFrame:   # kept for local scripts
    path = Path(path)
    return load_dataframe_bytes(path.read_bytes(), path.suffix)


def infer_schema(df: pd.DataFrame) -> list[dict]:
    return [{"name": str(c), "dtype": str(t)} for c, t in df.dtypes.items()]


def validate_primary_key(df: pd.DataFrame, pk: list[str]) -> None:
    if not pk:
        return
    missing = [c for c in pk if c not in df.columns]
    if missing:
        raise IngestError(f"Primary key column(s) not found in file: {missing}")
    dupes = int(df.duplicated(subset=pk).sum())
    if dupes:
        raise IngestError(f"{dupes} duplicate primary key value(s) found for {pk}")