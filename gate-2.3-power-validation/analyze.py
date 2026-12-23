#!/usr/bin/env python3
"""Correlate Gate 2.2-exact requests with power/thermal telemetry."""
import csv
import datetime
import json
import statistics
import sys

BASE = "/Users/kalachanddash/Developer/AutoForge-AI-OS/gate-2.3-power-validation"


def ts(s):
    return datetime.datetime.fromisoformat(s)


def load_json(p):
    return json.load(open(f"{BASE}/{p}", encoding="utf-8-sig"))


def telemetry():
    rows = []
    with open(f"{BASE}/telemetry.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("thermal_thrm_c"):
                rows.append((ts(r["ts"]), float(r["thermal_thrm_c"])))
    return rows


def nearest(tel, d):
    best = None
    for t, v in tel:
        delta = abs((d - t).total_seconds())
        if best is None or delta < best[0]:
            best = (delta, t, v)
    return best


def stats(vals):
    return {
        "n": len(vals),
        "mean": statistics.mean(vals),
        "min": min(vals),
        "max": max(vals),
        "median": statistics.median(vals),
        "stdev": statistics.stdev(vals) if len(vals) > 1 else 0.0,
    }


def main():
    tel = telemetry()
    A = load_json("phaseA_single_t4.json")
    B = load_json("phaseB_seq20_t4.json")

    print("=== ACPI THRM_0 THERMAL SAMPLES ===")
    for t, v in tel:
        print(f"   {t.strftime('%H:%M:%S')}  {v:6.2f} C")
    if tel:
        print(f"   thermal rise over run: {tel[0][1]:.2f} C -> {tel[-1][1]:.2f} C "
              f"(+{tel[-1][1]-tel[0][1]:.2f} C)")

    for label, rows in (("PHASE A (5 single-request)", A), ("PHASE B (20-request sequence)", B)):
        print(f"\n=== {label} ===")
        print(f"{'rep':>4} {'id':<20}{'ptok':>5}{'gtok':>6}{'pred_tok_s':>12}"
              f"{'therm_C':>9}{'lag_s':>7}")
        for r in rows:
            d = ts(r["ts"])
            _, _, v = nearest(tel, d)
            lag = abs((d - nearest(tel, d)[1]).total_seconds())
            flag = "  <== ANOMALY" if r["predicted_per_second"] < 45 else ""
            print(f"{r['rep']:>4} {r['id'][:19]:<20}{r['prompt_n']:>5}{r['predicted_n']:>6}"
                  f"{r['predicted_per_second']:>12.3f}{v:>9.2f}{lag:>7.1f}{flag}")

    va = [r["predicted_per_second"] for r in A]
    vb = [r["predicted_per_second"] for r in B]
    clean = [v for v in vb if v >= 45]
    out = {
        "phaseA": stats(va),
        "phaseB_all": stats(vb),
        "phaseB_excluding_outliers_below_45": stats(clean),
        "outliers": [round(v, 3) for v in vb if v < 45],
        "phaseB_repeat_means": {
            str(i): statistics.mean(
                [r["predicted_per_second"] for r in B if r["rep"] == i])
            for i in range(1, 6)
        },
        "decay_first_rep_to_last_rep_percent": 100 * (
            statistics.mean([r["predicted_per_second"] for r in B if r["rep"] == 5])
            / statistics.mean([r["predicted_per_second"] for r in B if r["rep"] == 1]) - 1),
        "thermal_start_c": tel[0][1] if tel else None,
        "thermal_end_c": tel[-1][1] if tel else None,
        "token_counts_match_gate22": {
            r["id"]: r["predicted_n"] for r in B[:4]
        },
    }
    with open(f"{BASE}/analysis.json", "w") as f:
        json.dump(out, f, indent=2)
    print("\n=== SUMMARY ===")
    print(f"Phase A mean           : {out['phaseA']['mean']:.3f} tok/s "
          f"(min {out['phaseA']['min']:.3f}, max {out['phaseA']['max']:.3f})")
    print(f"Phase B mean (all 20)  : {out['phaseB_all']['mean']:.3f} tok/s")
    print(f"Phase B mean (>=45)    : {out['phaseB_excluding_outliers_below_45']['mean']:.3f} tok/s "
          f"over n={out['phaseB_excluding_outliers_below_45']['n']}")
    print(f"Outliers <45 tok/s     : {out['outliers']}")
    print(f"rep1->rep5 change      : {out['decay_first_rep_to_last_rep_percent']:+.2f} %")
    print("Per-rep means          :", out["phaseB_repeat_means"])
    print(f"\nWrote {BASE}/analysis.json")


if __name__ == "__main__":
    main()
