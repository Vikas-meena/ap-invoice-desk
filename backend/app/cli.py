"""Command-line runner: the fastest feedback loop while building.

  python -m app.cli run S-01 S-04 path/to/invoice.pdf     run these in order on a fresh database
  python -m app.cli demo                                   run all ten samples in order
  python -m app.cli text S-01                              show the text the local reader sees
  python -m app.cli check                                  one small call to the configured model, to prove the key works
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from . import db
from .config import settings
from .money import inr
from .seed import dataset

MARK = {"PASS": "PASS", "WARN": "WARN", "FAIL": "FAIL", "SKIPPED": "skip"}


def _resolve(arg: str) -> tuple[Path, str | None]:
    s = dataset.sample(arg.upper())
    if s:
        return settings.SAMPLES_DIR / s["file"], s["id"]
    return Path(arg), None


def _fresh() -> None:
    settings.DATA_DIR = Path(tempfile.mkdtemp(prefix="apflow_cli_"))
    from .seed.seed_db import seed_if_empty
    conn = db.connect()
    db.init_schema(conn)
    seed_if_empty(conn)
    conn.close()


def run_one(arg: str, mode: str | None, verbose: bool) -> dict:
    from .pipeline.orchestrator import run_pipeline
    from .pipeline.stages.s1_intake import create_run
    from .repo import runs

    path, sample_id = _resolve(arg)
    conn = db.connect()
    run_id = create_run(conn, path.read_bytes(), path.name, source="SAMPLE" if sample_id else "UPLOAD", sample_id=sample_id)
    final = run_pipeline(run_id, mode)
    stages = runs.stage_results(conn, run_id)
    conn.close()
    print(f"\n{final['run_code']}  {sample_id or ''}  {path.name}")
    for s in stages:
        print(f"  {s['stage_no']} {s['stage_key']:16} {MARK[s['status']]:5} {s['effect']:6} {s['message']}")
        if verbose:
            for c in s["details"].get("checks", []):
                print(f"        - {c['id']:3} {c['status']:5} {c['message']}")
    print(f"  => {final['system_decision']}  {inr(final['grand_total_paise'])}  {final['decision_summary']}")
    if final["email_draft"]:
        print(f"  email to {final['email_draft']['to']}: {final['email_draft']['subject']}")
    return final


def check_model() -> int:
    """Proves the key, the model name and JSON output with one tiny request. Prints no secret."""
    from .extraction import llm_client
    from .extraction.llm_client import ModelError

    llm = settings.llm()
    if llm is None:
        print("No model key found. Put GEMINI_API_KEY=... in backend/.env (see .env.example).")
        return 1
    print(f"provider: {llm.provider}\nmodel:    {llm.model_id}\nendpoint: {llm.base_url}")
    try:
        content, meta = llm_client.chat([
            {"role": "system", "content": "Answer with one JSON object only."},
            {"role": "user", "content": 'Return exactly {"ok": true, "sum": <17 + 25>} with the sum filled in.'}])
        data = llm_client.parse_json(content)
    except ModelError as exc:
        print(f"FAILED ({exc.code}): {exc}")
        if exc.code == "MODEL_NOT_FOUND":
            try:
                names = [m for m in llm_client.list_models() if "embed" not in m]
                print("Models this key can use:\n  " + "\n  ".join(names))
                print(f"Set {llm.provider.upper()}_MODEL_ID in backend/.env to one of these.")
            except ModelError as inner:
                print(f"Could not list models ({inner.code}): {inner}")
        elif exc.code == "PROVIDER_ERROR":
            try:
                llm_client.list_models()
                print("The key is accepted (the model list loads), so this is the provider being busy or down. "
                      "Try again in a few minutes. Invoices are still read by the local readers meanwhile.")
            except ModelError as inner:
                print(f"The model list did not load either ({inner.code}): {inner}")
        return 1
    ok = data.get("ok") is True and data.get("sum") == 42
    print(f"answer:   {data}\nusage:    {meta.get('usage')}\n{'OK: the model is reachable and returns JSON.' if ok else 'Reached the model, but the answer was not the expected JSON.'}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("items", nargs="+"); r.add_argument("--mode"); r.add_argument("-v", action="store_true")
    d = sub.add_parser("demo"); d.add_argument("--mode"); d.add_argument("-v", action="store_true")
    t = sub.add_parser("text"); t.add_argument("item")
    sub.add_parser("check")
    args = ap.parse_args()

    if args.cmd == "check":
        return check_model()

    if args.cmd == "text":
        from .extraction.pdf_reader import read_pdf
        read = read_pdf(_resolve(args.item)[0])
        print(f"[{read.read_path}, {sum(p.chars for p in read.pages)} chars]\n{read.text}")
        return 0
    _fresh()
    items = args.items if args.cmd == "run" else [i["id"] for i in dataset.INVOICES]
    mismatches, unreadable = 0, []
    for item in items:
        final = run_one(item, args.mode, args.v)
        s = dataset.sample(item.upper())
        if args.cmd != "demo" or not s:
            continue
        if final["fallback_reason"] == "OCR_NOT_AVAILABLE":
            unreadable.append(s["id"])
            print("  (scanned sample: needs a model API key or Tesseract on this machine)")
        elif s["expect"] != final["system_decision"]:
            mismatches += 1
            print(f"  !! expected {s['expect']}")
    if args.cmd == "demo":
        read = len(items) - len(unreadable)
        print(f"\n{read - mismatches}/{read} samples that could be read gave the expected decision")
        if unreadable:
            print(f"{len(unreadable)} scanned sample(s) could not be read here ({', '.join(unreadable)}): "
                  "set GEMINI_API_KEY or install Tesseract")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
