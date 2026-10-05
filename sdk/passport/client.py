import warnings
from contextlib import contextmanager

import httpx
import pandas as pd


class PassportError(Exception):
    pass


class Passport:
    def __init__(self, base_url: str, api_key: str, dataset: str, actor: str = "sdk",
                 create_if_missing: bool = False, primary_key: list[str] | None = None,
                 timeout: float = 120):
        self._c = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v1",
            headers={"X-API-Key": api_key, "X-Actor": actor},
            timeout=timeout,
        )
        self.dataset_name = dataset
        self.dataset_id = self._resolve(dataset, create_if_missing, primary_key or [])

    # ---- internals ----
    def _req(self, method: str, url: str, **kw):
        try:
            r = self._c.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise PassportError(f"Cannot reach the passport API: {e}") from e
        if r.status_code >= 400:
            try:
                msg = r.json()["error"]["message"]
            except Exception:
                msg = r.text[:200]
            raise PassportError(f"{r.status_code}: {msg}")
        return r.json()

    def _resolve(self, name, create, pk) -> int:
        for d in self._req("GET", "/datasets"):
            if d["name"] == name:
                return d["id"]
        if not create:
            raise PassportError(f"Dataset '{name}' not found (use create_if_missing=True)")
        return self._req("POST", "/datasets", json={"name": name, "primary_key": pk})["id"]

    # ---- public API ----
    def versions(self) -> list[dict]:
        return self._req("GET", f"/datasets/{self.dataset_id}/versions")

    def latest_version(self) -> int | None:
        vs = self.versions()
        return vs[-1]["version_no"] if vs else None

    def upload(self, df: pd.DataFrame, file_name: str = "data.csv") -> int:
        content = df.to_csv(index=False).encode()
        v = self._req("POST", f"/datasets/{self.dataset_id}/versions",
                      files={"file": (file_name, content, "text/csv")})
        return v["version_no"]

    def log_transformation(self, type: str, from_version: int, to_version: int,
                           params: dict | None = None, description: str | None = None) -> dict:
        return self._req("POST", f"/datasets/{self.dataset_id}/transformations", json={
            "type": type, "params": params or {}, "description": description,
            "from_version": from_version, "to_version": to_version})

    def diff(self, a: int, b: int, limit: int = 100) -> dict:
        return self._req("GET", f"/datasets/{self.dataset_id}/diff",
                         params={"from": a, "to": b, "limit": limit})

    def verify(self) -> dict:
        return self._req("POST", f"/datasets/{self.dataset_id}/passport/verify")

    @contextmanager
    def transform(self, type: str, params: dict | None = None,
                  description: str | None = None, from_version: int | None = None):
        src = from_version if from_version is not None else self.latest_version()
        if src is None:
            raise PassportError("Dataset has no versions yet; call upload(df) first")
        step = _Step(self, type, params, description, src)
        yield step          # if the block raises, nothing is uploaded or logged
        if step.to_version is None:
            warnings.warn("transform block ended without t.commit(df): nothing was recorded")


class _Step:
    def __init__(self, p: Passport, type, params, description, from_version):
        self._p, self.type, self.params = p, type, params
        self.description, self.from_version = description, from_version
        self.to_version: int | None = None

    def commit(self, df: pd.DataFrame) -> int:
        if self.to_version is not None:
            raise PassportError("commit() already called for this step")
        to_v = self._p.upload(df)
        self._p.log_transformation(self.type, self.from_version, to_v,
                                   self.params, self.description)
        self.to_version = to_v
        print(f"[passport] {self.type}: v{self.from_version} -> v{to_v}")
        return to_v