"""Dataset Passport - Tamper Demonstration Script

Usage:
  uv run python -m scripts.tamper_demo [OPTIONS]

Options:
  --dataset <id_or_name>   Target dataset (default: "Loan Applications (demo)")
  --mode <mode>            Tamper mode: file, entry, delete, restore, verify, demo
  --version <no>           Target version for file tamper (default: 1)
  --seq <no>               Target sequence number for entry tamper / delete (default: 2)
  --api-url <url>          Base API URL (default: http://localhost:8000/api/v1)

Examples:
  # Tamper a stored CSV file on disk:
  uv run python -m scripts.tamper_demo --mode file

  # Tamper a passport entry payload in the database:
  uv run python -m scripts.tamper_demo --mode entry

  # Delete an entry to simulate chain sequence gap:
  uv run python -m scripts.tamper_demo --mode delete

  # Verify current integrity:
  uv run python -m scripts.tamper_demo --mode verify

  # Restore all tampered data back to valid state:
  uv run python -m scripts.tamper_demo --mode restore

  # Run full automated demonstration:
  uv run python -m scripts.tamper_demo --mode demo
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.storage import storage
from app.crud.passport import verify_chain
from app.db.session import SessionLocal
from app.models import Dataset, DatasetVersion, PassportEntry

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def get_state_file() -> Path:
    return Path(storage.root) / ".tamper_demo_state.json"


# Terminal styling
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


def log_info(msg: str):
    print(f"{CYAN}[INFO]{RESET} {msg}")


def log_success(msg: str):
    print(f"{GREEN}[OK]{RESET} {msg}")


def log_warn(msg: str):
    print(f"{YELLOW}[WARN]{RESET} {msg}")


def log_error(msg: str):
    print(f"{RED}[FAIL]{RESET} {msg}")


def load_state() -> dict[str, Any]:
    sf = get_state_file()
    if sf.exists():
        try:
            return json.loads(sf.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"tampered_files": [], "tampered_entries": {}, "deleted_entries": []}


def save_state(state: dict[str, Any]):
    sf = get_state_file()
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(json.dumps(state, indent=2), encoding="utf-8")


def clear_state():
    sf = get_state_file()
    if sf.exists():
        sf.unlink()


def get_target_dataset(db, identifier: str | None = None) -> Dataset:
    if identifier:
        if identifier.isdigit():
            ds = db.execute(select(Dataset).where(Dataset.id == int(identifier))).scalar_one_or_none()
        else:
            ds = db.execute(select(Dataset).where(Dataset.name == identifier)).scalar_one_or_none()
        if not ds:
            raise ValueError(f"Dataset '{identifier}' not found in database.")
        return ds

    # Default lookup: "Loan Applications (demo)" or first dataset
    ds = db.execute(
        select(Dataset).where(Dataset.name == "Loan Applications (demo)")
    ).scalar_one_or_none()
    if not ds:
        ds = db.execute(select(Dataset).order_by(Dataset.id)).scalars().first()
    if not ds:
        raise ValueError("No datasets found in database. Run 'uv run python -m scripts.seed_demo' first.")
    return ds


def query_verify(dataset_id: int, api_url: str | None = None, session_factory=None) -> dict[str, Any]:
    """Verify via running API if available, else fallback to direct DB verification."""
    api_base = api_url or os.environ.get("API_URL", "http://localhost:8000/api/v1")
    api_key = get_settings().api_key

    try:
        with httpx.Client(base_url=api_base, headers={"X-API-Key": api_key}, timeout=5.0) as client:
            r = client.post(f"/datasets/{dataset_id}/passport/verify")
            if r.status_code == 200:
                data = r.json()
                data["_source"] = f"API ({api_base})"
                return data
    except Exception:
        pass

    # Direct database verification fallback
    sf = session_factory or SessionLocal
    with sf() as db:
        data = verify_chain(db, dataset_id)
        data["_source"] = "Direct Database"
        return data


def print_verification_report(result: dict[str, Any], title: str = "Integrity Verification Report"):
    print("\n" + "=" * 70)
    print(f" {BOLD}{title}{RESET}  {DIM}(via {result.get('_source', 'verifier')}){RESET}")
    print("=" * 70)

    if result.get("valid"):
        print(f" {GREEN}{BOLD}STATUS: VALID (INTACT){RESET}")
        print(f" {GREEN}[OK] Hash chain is intact and all stored files match their recorded digests.{RESET}")
        print(f"   Entries checked: {result.get('entries_checked', 0)}")
    else:
        print(f" {RED}{BOLD}STATUS: TAMPER DETECTED (INVALID){RESET}")
        print(f"   Entries checked: {result.get('entries_checked', 0)}")

        # 1. Chain breakage check
        if result.get("first_broken_seq") is not None:
            print(f"\n {RED}{BOLD}[!] HASH CHAIN TAMPERING DETECTED{RESET}")
            print(f"   First broken entry seq : {BOLD}#{result['first_broken_seq']}{RESET}")
            print(f"   Failure reason         : {YELLOW}{result.get('reason')}{RESET}")

        # 2. File mismatch check
        file_mismatches = result.get("file_mismatches", [])
        if file_mismatches:
            print(f"\n {RED}{BOLD}[!] STORED FILE TAMPERING DETECTED{RESET}")
            for m in file_mismatches:
                v_no = m.get("version_no")
                exp = m.get("expected", "")
                act = m.get("actual", "")
                print(f"   - Version {v_no}:")
                print(f"       Expected SHA-256 : {exp}")
                print(f"       Actual on disk   : {RED}{act}{RESET}")

    print("=" * 70 + "\n")


def tamper_file(dataset_id: int, version_no: int = 1, session_factory=None) -> bool:
    sf = session_factory or SessionLocal
    with sf() as db:
        version = db.execute(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == dataset_id, DatasetVersion.version_no == version_no)
        ).scalar_one_or_none()

        if not version:
            log_error(f"Version {version_no} for dataset {dataset_id} does not exist.")
            return False

        file_path = Path(version.file_path)
        if not file_path.exists():
            log_error(f"File {file_path} not found on disk.")
            return False

        bak_path = file_path.with_suffix(file_path.suffix + ".tamper_bak")
        if not bak_path.exists():
            shutil.copyfile(file_path, bak_path)

        # Append malicious tampered content
        tamper_payload = b"\n99999,Tampered Malicious Applicant,1000000\n"
        with open(file_path, "ab") as f:
            f.write(tamper_payload)

        state = load_state()
        if str(file_path) not in state["tampered_files"]:
            state["tampered_files"].append(str(file_path))
        save_state(state)

        log_warn(f"Tampered with stored file: {file_path}")
        log_info(f"Appended fake record to version {version_no}. Backup saved at {bak_path.name}")
        return True


def tamper_entry(dataset_id: int, seq: int = 2, session_factory=None) -> bool:
    sf = session_factory or SessionLocal
    with sf() as db:
        entry = db.execute(
            select(PassportEntry)
            .where(PassportEntry.dataset_id == dataset_id, PassportEntry.seq == seq)
        ).scalar_one_or_none()

        if not entry:
            log_error(f"Passport entry seq #{seq} for dataset {dataset_id} does not exist.")
            return False

        state = load_state()
        if str(entry.id) not in state["tampered_entries"]:
            state["tampered_entries"][str(entry.id)] = {
                "id": entry.id,
                "dataset_id": dataset_id,
                "seq": entry.seq,
                "payload": entry.payload,
            }
            save_state(state)

        old_row_count = entry.payload.get("row_count", "unknown")
        # Tamper payload content without updating hash
        tampered_payload = dict(entry.payload)
        tampered_payload["row_count"] = 999999
        tampered_payload["malicious_note"] = "Unauthorized database record modification"
        entry.payload = tampered_payload
        db.commit()

        log_warn(f"Tampered passport entry #{seq} (id: {entry.id}) in database.")
        log_info(f"Changed row_count from {old_row_count} to 999999 without recomputing hash.")
        return True


def tamper_delete(dataset_id: int, seq: int = 2, session_factory=None) -> bool:
    sf = session_factory or SessionLocal
    with sf() as db:
        entry = db.execute(
            select(PassportEntry)
            .where(PassportEntry.dataset_id == dataset_id, PassportEntry.seq == seq)
        ).scalar_one_or_none()

        if not entry:
            log_error(f"Passport entry seq #{seq} for dataset {dataset_id} does not exist.")
            return False

        state = load_state()
        state["deleted_entries"].append({
            "id": entry.id,
            "dataset_id": entry.dataset_id,
            "seq": entry.seq,
            "entry_type": entry.entry_type,
            "version_id": entry.version_id,
            "transformation_id": entry.transformation_id,
            "payload": entry.payload,
            "actor_type": entry.actor_type,
            "actor_label": entry.actor_label,
            "created_at": entry.created_at.isoformat(),
            "prev_hash": entry.prev_hash,
            "entry_hash": entry.entry_hash,
        })
        save_state(state)

        db.delete(entry)
        db.commit()

        log_warn(f"Deleted passport entry #{seq} from database.")
        log_info(f"Created a sequence gap and broken prev_hash linkage.")
        return True


def restore_all(dataset_id: int, session_factory=None) -> bool:
    state = load_state()
    restored_count = 0

    # 1. Restore tampered files from backup
    storage_root = Path(storage.root)
    for bak_path in storage_root.rglob("*.tamper_bak"):
        orig_path = bak_path.with_suffix("")
        shutil.copyfile(bak_path, orig_path)
        bak_path.unlink()
        log_success(f"Restored file {orig_path}")
        restored_count += 1

    # 2. Restore tampered database entries
    sf = session_factory or SessionLocal
    with sf() as db:
        for entry_id_str, data in state.get("tampered_entries", {}).items():
            entry_id = int(entry_id_str)
            entry = db.execute(
                select(PassportEntry).where(PassportEntry.id == entry_id)
            ).scalar_one_or_none()
            if entry:
                entry.payload = data["payload"]
                restored_count += 1
                log_success(f"Restored entry #{data['seq']} payload")

        # 3. Restore deleted entries
        for d in state.get("deleted_entries", []):
            existing = db.execute(
                select(PassportEntry).where(
                    PassportEntry.dataset_id == d["dataset_id"],
                    PassportEntry.seq == d["seq"],
                )
            ).scalar_one_or_none()
            if not existing:
                dt = datetime.fromisoformat(d["created_at"])
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                new_entry = PassportEntry(
                    id=d["id"],
                    dataset_id=d["dataset_id"],
                    seq=d["seq"],
                    entry_type=d["entry_type"],
                    version_id=d["version_id"],
                    transformation_id=d["transformation_id"],
                    payload=d["payload"],
                    actor_type=d["actor_type"],
                    actor_label=d["actor_label"],
                    created_at=dt,
                    prev_hash=d["prev_hash"],
                    entry_hash=d["entry_hash"],
                )
                db.add(new_entry)
                restored_count += 1
                log_success(f"Re-inserted deleted entry #{d['seq']}")

        db.commit()

    clear_state()
    log_success(f"All components restored to clean state ({restored_count} item(s) restored).")
    return True


def run_full_demo(dataset_id: int, api_url: str | None = None):
    print(f"\n{BOLD}{CYAN}=== RUNNING AUTOMATED TAMPER & DETECTION DEMO ==={RESET}\n")

    # Step 0: Ensure starting clean
    log_info("Ensuring clean initial state...")
    restore_all(dataset_id)
    initial = query_verify(dataset_id, api_url)
    print_verification_report(initial, "Step 1: Baseline Integrity Check")
    if not initial.get("valid"):
        log_error("Initial state is not valid. Please seed dataset first.")
        return

    # Step 2: File Tampering
    print(f"\n{BOLD}[DEMO STEP 2] Simulating unauthorized storage file edit...{RESET}")
    tamper_file(dataset_id, version_no=1)
    file_tamper_result = query_verify(dataset_id, api_url)
    print_verification_report(file_tamper_result, "Step 2: Verification after File Tampering")
    assert not file_tamper_result["valid"], "File tamper was not detected!"
    assert file_tamper_result.get("file_mismatches"), "File mismatch was not reported!"
    log_success("File tampering was successfully caught!")

    # Step 3: Restore File
    print(f"\n{BOLD}[DEMO STEP 3] Restoring file from backup...{RESET}")
    restore_all(dataset_id)
    restored_file_result = query_verify(dataset_id, api_url)
    print_verification_report(restored_file_result, "Step 3: Verification after File Restoration")
    assert restored_file_result["valid"], "State was not clean after file restore!"

    # Step 4: Entry Hash Tampering
    print(f"\n{BOLD}[DEMO STEP 4] Simulating direct database entry modification...{RESET}")
    tamper_entry(dataset_id, seq=2)
    entry_tamper_result = query_verify(dataset_id, api_url)
    print_verification_report(entry_tamper_result, "Step 4: Verification after Entry Tampering")
    assert not entry_tamper_result["valid"], "Entry tamper was not detected!"
    assert entry_tamper_result.get("first_broken_seq") == 2, "Expected broken seq 2!"
    log_success("Entry hash mismatch was successfully caught at sequence #2!")

    # Step 5: Final Clean Restore
    print(f"\n{BOLD}[DEMO STEP 5] Restoring database entry to clean state...{RESET}")
    restore_all(dataset_id)
    final_result = query_verify(dataset_id, api_url)
    print_verification_report(final_result, "Step 5: Final Integrity Check")
    assert final_result["valid"], "Final state was not valid!"

    print(f"\n{BOLD}{GREEN}[OK] DEMO COMPLETE: All tamper vectors accurately detected and recovered!{RESET}\n")


def interactive_menu(dataset_id: int, ds_name: str, api_url: str | None = None):
    while True:
        print("\n" + "=" * 60)
        print(f" {BOLD}DATASET PASSPORT - TAMPER DEMONSTRATION{RESET}")
        print(f" Target Dataset: {CYAN}{ds_name}{RESET} (ID: {dataset_id})")
        print("=" * 60)
        print(" [1] Verify current integrity")
        print(" [2] Tamper stored file on disk (file mismatch)")
        print(" [3] Tamper database entry payload (hash mismatch)")
        print(" [4] Delete passport entry (sequence gap / broken link)")
        print(" [5] Restore all tampered data (reset to clean state)")
        print(" [6] Run full automated demonstration")
        print(" [0] Exit")
        print("-" * 60)

        choice = input("Select an option [0-6]: ").strip()
        if choice == "0":
            break
        elif choice == "1":
            r = query_verify(dataset_id, api_url)
            print_verification_report(r)
        elif choice == "2":
            v_no = input("Version number to tamper [default 1]: ").strip()
            v = int(v_no) if v_no.isdigit() else 1
            if tamper_file(dataset_id, version_no=v):
                r = query_verify(dataset_id, api_url)
                print_verification_report(r, f"Verification After Tampering Version {v}")
        elif choice == "3":
            seq_no = input("Entry seq to tamper [default 2]: ").strip()
            s = int(seq_no) if seq_no.isdigit() else 2
            if tamper_entry(dataset_id, seq=s):
                r = query_verify(dataset_id, api_url)
                print_verification_report(r, f"Verification After Tampering Seq #{s}")
        elif choice == "4":
            seq_no = input("Entry seq to delete [default 2]: ").strip()
            s = int(seq_no) if seq_no.isdigit() else 2
            if tamper_delete(dataset_id, seq=s):
                r = query_verify(dataset_id, api_url)
                print_verification_report(r, f"Verification After Deleting Seq #{s}")
        elif choice == "5":
            restore_all(dataset_id)
            r = query_verify(dataset_id, api_url)
            print_verification_report(r, "Verification After Restoration")
        elif choice == "6":
            run_full_demo(dataset_id, api_url)
        else:
            print("Invalid option. Please choose between 0 and 6.")


def main():
    parser = argparse.ArgumentParser(description="Dataset Passport Tamper Demonstration Utility")
    parser.add_argument("--dataset", help="Dataset ID or name (default: 'Loan Applications (demo)')")
    parser.add_argument("--mode", choices=["file", "entry", "delete", "restore", "verify", "demo"],
                        help="Action to perform")
    parser.add_argument("--version", type=int, default=1, help="Version number for file tamper (default: 1)")
    parser.add_argument("--seq", type=int, default=2, help="Sequence number for entry tamper / delete (default: 2)")
    parser.add_argument("--api-url", help="Base API URL (default: http://localhost:8000/api/v1)")

    args = parser.parse_args()

    with SessionLocal() as db:
        ds = get_target_dataset(db, args.dataset)
        ds_id, ds_name = ds.id, ds.name

    if args.mode is None:
        interactive_menu(ds_id, ds_name, args.api_url)
        return

    if args.mode == "verify":
        r = query_verify(ds_id, args.api_url)
        print_verification_report(r)
    elif args.mode == "file":
        if tamper_file(ds_id, version_no=args.version):
            r = query_verify(ds_id, args.api_url)
            print_verification_report(r, f"Verification After Tampering Version {args.version}")
    elif args.mode == "entry":
        if tamper_entry(ds_id, seq=args.seq):
            r = query_verify(ds_id, args.api_url)
            print_verification_report(r, f"Verification After Tampering Seq #{args.seq}")
    elif args.mode == "delete":
        if tamper_delete(ds_id, seq=args.seq):
            r = query_verify(ds_id, args.api_url)
            print_verification_report(r, f"Verification After Deleting Seq #{args.seq}")
    elif args.mode == "restore":
        restore_all(ds_id)
        r = query_verify(ds_id, args.api_url)
        print_verification_report(r, "Verification After Restoration")
    elif args.mode == "demo":
        run_full_demo(ds_id, args.api_url)


if __name__ == "__main__":
    main()
