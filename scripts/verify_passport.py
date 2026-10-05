"""Standalone: python scripts/verify_passport.py passport_1.json   (no server, no DB, no pip)"""
import hashlib
import json
import sys

GENESIS = "0" * 64
HASHED = ["dataset_id", "seq", "entry_type", "version_id", "transformation_id",
          "payload", "actor_type", "actor_label", "created_at", "prev_hash"]


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def entry_hash(entry: dict) -> str:
    fields = {k: entry[k] for k in HASHED}
    return hashlib.sha256(canonical_json(fields).encode("utf-8")).hexdigest()


def verify(data: dict) -> dict:
    result = {"valid": True, "entries_checked": 0, "first_broken_seq": None,
              "reason": None, "problems": []}
    expected_prev, expected_seq = GENESIS, 1

    for e in data["entries"]:
        problem = None
        if e["seq"] != expected_seq:
            problem = f"sequence gap: expected {expected_seq}, found {e['seq']}"
        elif e["prev_hash"] != expected_prev:
            problem = "prev_hash does not match previous entry"
        elif entry_hash(e) != e["entry_hash"]:
            problem = "entry content does not match its hash"
        if problem:
            result.update(valid=False, first_broken_seq=e["seq"], reason=problem)
            break
        result["entries_checked"] += 1
        expected_prev, expected_seq = e["entry_hash"], e["seq"] + 1

    # Cross-check: exported version list must agree with hashed VERSION_ADDED entries.
    recorded = {e["payload"].get("version_no"): e["payload"].get("file_sha256")
                for e in data["entries"] if e["entry_type"] == "VERSION_ADDED"}
    for v in data.get("versions", []):
        if recorded.get(v["version_no"]) != v["file_sha256"]:
            result["valid"] = False
            result["problems"].append(
                f"version {v['version_no']}: file hash differs from the chained record")
    return result


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python verify_passport.py <passport.json>")
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    r = verify(data)
    print(f"dataset: {data.get('dataset', {}).get('name')}")
    print(f"entries checked: {r['entries_checked']} / {len(data['entries'])}")
    if r["valid"]:
        print("RESULT: VALID. Hash chain is intact.")
    else:
        if r["first_broken_seq"] is not None:
            print(f"RESULT: INVALID at entry {r['first_broken_seq']}: {r['reason']}")
        for p in r["problems"]:
            print(f"RESULT: INVALID. {p}")
    sys.exit(0 if r["valid"] else 1)


if __name__ == "__main__":
    main()