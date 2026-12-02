"""Idempotent seeding: reference data, then seeded history through the real pipeline."""
from __future__ import annotations

import json
import logging

from ..config import settings
from ..repo import audit
from ..rules.vendor_match import normalise_name
from . import dataset

log = logging.getLogger("seed")


def seed_if_empty(conn) -> dict:
    if conn.execute("SELECT COUNT(*) FROM vendors").fetchone()[0]:
        return {"seeded": False}
    ids = {}
    for v in dataset.VENDORS:
        cur = conn.execute(
            "INSERT INTO vendors (vendor_code, legal_name, name_norm, gstin, state_code, contact_email) VALUES (?,?,?,?,?,?)",
            (v["code"], v["name"], normalise_name(v["name"]), v["gstin"], v["state"], v["email"]))
        ids[v["code"]] = cur.lastrowid
    for po in dataset.PURCHASE_ORDERS:
        t = dataset.totals(po)
        lines = [{"description": d, "hsn_sac": h, "quantity": q, "unit": u, "unit_price_paise": p * 100}
                 for d, h, q, u, p in po["lines"]]
        conn.execute(
            "INSERT INTO purchase_orders (po_number, vendor_id, po_date, description, line_items_json, taxable_paise,"
            " gst_rate_bp, total_paise) VALUES (?,?,?,?,?,?,?,?)",
            (po["number"], ids[po["vendor"]], po["date"], po["description"], json.dumps(lines),
             t["taxable"] * 100, dataset.GST_RATE * 100, t["total"] * 100))
    audit.append(conn, None, "SYSTEM", "seed", "DATA_SEEDED",
                 payload={"vendors": len(dataset.VENDORS), "purchase_orders": len(dataset.PURCHASE_ORDERS)})
    seeded_runs = _seed_history(conn)
    return {"seeded": True, "vendors": len(dataset.VENDORS), "purchase_orders": len(dataset.PURCHASE_ORDERS),
            "seeded_runs": seeded_runs}


def _seed_history(conn) -> int:
    """Seeded invoices go through the same nine stages as any other, using the local reader."""
    from ..pipeline.orchestrator import run_pipeline
    from ..pipeline.stages.s1_intake import create_run

    count = 0
    for inv in dataset.SEED_INVOICES:
        path = settings.SAMPLES_DIR / inv["file"]
        if not path.exists():
            log.warning("seed invoice %s is missing; run `make samples`", path)
            continue
        run_id = create_run(conn, path.read_bytes(), path.name, source="SEED", sample_id=inv["id"], run_code=inv["id"])
        final = run_pipeline(run_id, mode="fallback")
        if final["final_status"] != "APPROVED":
            log.warning("seed invoice %s ended as %s: %s", inv["id"], final["final_status"], final["decision_summary"])
        count += 1
    return count
