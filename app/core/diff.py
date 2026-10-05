import json
import math
from collections import Counter

import numpy as np
import pandas as pd

NULL = "\x00null"  # sentinel so missing values compare cleanly
SEP = "\x1f"


def _cell(v) -> str:
    """Normalize any cell to a comparable string: 30 == 30.0, NaN == None."""
    if isinstance(v, (list, dict)):
        return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
    if v is None or v is pd.NA or v is pd.NaT:
        return NULL
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            v = v.item()
        except Exception:
            pass
    if isinstance(v, float):
        if math.isnan(v):
            return NULL
        if v.is_integer():
            return str(int(v))
    return str(v)


def _norm(df: pd.DataFrame) -> pd.DataFrame:
    return df.astype(object).map(_cell)


def _out(v):
    return None if v == NULL else v


def _diff_by_key(na, nb, pk, limit, offset):
    ia, ib = na.set_index(pk), nb.set_index(pk)
    common = ia.index.intersection(ib.index)
    added_idx = ib.index.difference(ia.index)
    deleted_idx = ia.index.difference(ib.index)
    cols = [c for c in ia.columns if c in ib.columns]

    a_c, b_c = ia.loc[common], ib.loc[common]
    a_v, b_v = a_c[cols].to_numpy(), b_c[cols].to_numpy()
    mask = a_v != b_v
    changed_rows = np.flatnonzero(mask.any(axis=1)) if cols else np.array([], dtype=int)
    col_changes = {c: int(mask[:, j].sum()) for j, c in enumerate(cols) if mask[:, j].any()}

    def key_dict(k):
        vals = (k,) if len(pk) == 1 else k
        return dict(zip(pk, [_out(x) for x in vals]))

    def rows_of(frame, idx):
        sub = frame.loc[idx[offset:offset + limit]].reset_index()
        return [{k: _out(v) for k, v in r.items()} for r in sub.to_dict("records")]

    modified = [
        {"key": key_dict(common[i]),
         "changes": [{"column": cols[j], "old": _out(a_v[i, j]), "new": _out(b_v[i, j])}
                     for j in np.flatnonzero(mask[i])]}
        for i in changed_rows[offset:offset + limit]
    ]
    rows = {"added": rows_of(ib, added_idx), "deleted": rows_of(ia, deleted_idx),
            "modified": modified}
    counts = {"added": len(added_idx), "deleted": len(deleted_idx),
              "modified": len(changed_rows), "unchanged": len(common) - len(changed_rows)}
    return counts, rows, col_changes, (a_c, b_c)


def _diff_by_hash(na, nb, limit, offset):
    cols = [c for c in na.columns if c in nb.columns]

    def keys(n):
        return [SEP.join(t) for t in n[cols].itertuples(index=False, name=None)]

    ca, cb = Counter(keys(na)), Counter(keys(nb))
    add_c, del_c = cb - ca, ca - cb

    def expand(counter):
        if limit <= 0:
            return []
        out, skip = [], offset
        for key, n in counter.items():
            for _ in range(n):
                if skip:
                    skip -= 1
                    continue
                if len(out) >= limit:
                    return out
                out.append({c: _out(v) for c, v in zip(cols, key.split(SEP))})
        return out

    counts = {"added": sum(add_c.values()), "deleted": sum(del_c.values()),
              "modified": None, "unchanged": sum((ca & cb).values())}
    rows = {"added": expand(add_c), "deleted": expand(del_c), "modified": []}
    aligned = (na.reset_index(drop=True), nb.reset_index(drop=True)) if len(na) == len(nb) else None
    return counts, rows, {}, aligned


def diff_frames(a: pd.DataFrame, b: pd.DataFrame, pk: list[str] | None,
                limit: int = 100, offset: int = 0) -> dict:
    """All row values in the result are normalized strings (None = missing)."""
    pk = list(pk or [])
    warnings: list[str] = []
    na, nb = _norm(a), _norm(b)
    a_cols, b_cols = list(a.columns), list(b.columns)

    removed = [c for c in a_cols if c not in b_cols]
    added_cols = [c for c in b_cols if c not in a_cols]
    dtype_changed = [{"column": c, "from": str(a[c].dtype), "to": str(b[c].dtype)}
                     for c in a_cols if c in b_cols and str(a[c].dtype) != str(b[c].dtype)]

    use_pk = bool(pk) and all(c in a_cols and c in b_cols for c in pk)
    if not pk:
        warnings.append("No primary key configured: rows can only be added or deleted, not modified.")
    elif not use_pk:
        warnings.append(f"Primary key {pk} is missing in one version; fell back to row-hash comparison.")

    if use_pk:
        counts, rows, col_changes, aligned = _diff_by_key(na, nb, pk, limit, offset)
    else:
        counts, rows, col_changes, aligned = _diff_by_hash(na, nb, limit, offset)

    renames, used = [], set()
    if aligned is not None and len(aligned[0]) > 0:
        ra, rb = aligned
        for r in removed:
            for c in added_cols:
                if c in used or str(a[r].dtype) != str(b[c].dtype):
                    continue
                if (ra[r].to_numpy() == rb[c].to_numpy()).all():
                    renames.append({"from": r, "to": c})
                    used.add(c)
                    break

    summary = {
        "mode": "primary_key" if use_pk else "row_hash",
        "rows_a": int(len(a)), "rows_b": int(len(b)), "row_delta": int(len(b) - len(a)),
        "added": counts["added"], "deleted": counts["deleted"],
        "modified": counts["modified"], "unchanged": counts["unchanged"],
        "columns_added": len(added_cols), "columns_removed": len(removed),
        "columns_dtype_changed": len(dtype_changed),
    }
    return {
        "mode": summary["mode"],
        "summary": {k: (int(v) if isinstance(v, (int, np.integer)) and not isinstance(v, bool) else v)
                    for k, v in summary.items()},
        "schema_diff": {"columns_added": added_cols, "columns_removed": removed,
                        "dtype_changed": dtype_changed, "possible_renames": renames},
        "rows": rows,
        "column_changes": col_changes,
        "warnings": warnings,
        "page": {"limit": limit, "offset": offset},
    }