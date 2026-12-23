#!/usr/bin/env python3
"""Consolidate Gate 2.3 reconciliation evidence into a single findings file."""
import glob
import json
import os
import statistics

BASE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.join(BASE, "evidence")


def load(name):
    with open(os.path.join(EV, name), encoding="utf-8-sig") as fh:
        return json.load(fh)


findings = {}

sweep = {}
for threads in (2, 4, 8):
    d = load("sweep_t%d.json" % threads)
    exact = [r["native_predicted_per_second"] for r in d["gate22_exact_prompts"]]
    sust = [r["native_predicted_per_second"] for r in d["sustained_256tok"]]
    sweep[str(threads)] = {
        "threads": threads,
        "server_load_seconds": d["server_load_seconds"],
        "native_tok_s_gate22_prompts": [round(x, 3) for x in exact],
        "native_tok_s_mean_gate22_prompts": round(statistics.mean(exact), 3),
        "native_tok_s_sustained_256": [round(x, 3) for x in sust],
        "native_tok_s_mean_sustained_256": round(statistics.mean(sust), 3),
        "telemetry": d["telemetry"],
    }
findings["single_worker_thread_sweep"] = sweep

g22 = load("gate22_exact_t4.json")
vals = [r["predicted_per_second"] for r in g22]
findings["gate22_exact_reproduction_t4"] = {
    "requests": len(g22),
    "predicted_n_per_prompt": {r["id"]: r["predicted_n"] for r in g22[:4]},
    "native_tok_s_all": [round(v, 3) for v in vals],
    "native_tok_s_mean": round(statistics.mean(vals), 3),
    "native_tok_s_mean_rep1": round(statistics.mean(vals[:4]), 3),
    "native_tok_s_mean_rep2": round(statistics.mean(vals[4:8]), 3),
    "native_tok_s_mean_rep3": round(statistics.mean(vals[8:12]), 3),
    "native_tok_s_mean_rep4": round(statistics.mean(vals[12:16]), 3),
    "native_tok_s_mean_rep5": round(statistics.mean(vals[16:20]), 3),
    "decline_rep1_to_rep5_pct": round(
        100 * (statistics.mean(vals[16:20]) / statistics.mean(vals[:4]) - 1), 2),
}

conc = {}
for path in sorted(glob.glob(os.path.join(EV, "conc_*.json"))):
    d = load(os.path.basename(path))
    rounds = d["rounds"]
    gen = [r["aggregate_gen_tok_s"] for r in rounds]
    conc[d["spec"]] = {
        "workers": d["workers"],
        "threads_each": d["threads_each"],
        "total_threads": d["workers"] * d["threads_each"],
        "total_gen_tokens": rounds[0]["total_gen_tokens"],
        "aggregate_gen_tok_s_rounds": gen,
        "aggregate_gen_tok_s_mean": round(statistics.mean(gen), 3),
        "benchmark_wall_tok_s_rounds": [r["benchmark_wall_tok_s"] for r in rounds],
        "per_worker_native_rounds": [r["per_worker_native"] for r in rounds],
        "process_count": d["process_count"],
        "total_ws_mb": d["total_ws_mb"],
        "ram_free_mb": d["ram_free_mb"],
        "pf_used_mb": d["pf_used_mb"],
        "pf_peak_mb": d["pf_peak_mb"],
    }
findings["concurrency_generation_ceiling"] = conc

task = {}
for path in sorted(glob.glob(os.path.join(EV, "task_*.json"))):
    name = os.path.basename(path)
    if name.startswith("taskraw_"):
        continue
    d = load(name)
    task[d["spec"]] = {
        "workers": d["workers"],
        "threads_each": d["threads_each"],
        "total_threads": d["workers"] * d["threads_each"],
        "jobs": d["jobs"],
        "A_server_generation_tok_s": d["A_server_generation_tok_s"],
        "B_client_end_to_end_tok_s": d["B_client_end_to_end_tok_s"],
        "C_useful_tok_s": d["C_useful_tok_s"],
        "D_useful_jobs_per_s": d["D_useful_jobs_per_s"],
        "E_aggregate_stream_tok_s": d["E_aggregate_stream_tok_s"],
        "totals": d["totals"],
        "correctness": d["correctness"],
        "telemetry": d["telemetry"],
    }
findings["realistic_task_benchmark"] = task

out = os.path.join(EV, "CONSOLIDATED_FINDINGS.json")
with open(out, "w", encoding="utf-8") as fh:
    json.dump(findings, fh, indent=1)

print("wrote", out)
print()
print("== SINGLE-WORKER THREAD SCALING (native llama.cpp decode tok/s) ==")
for t in ("2", "4", "8"):
    s = sweep[t]
    print("  t=%s: gate22-prompts %.3f | sustained-256 %.3f" % (
        t, s["native_tok_s_mean_gate22_prompts"], s["native_tok_s_mean_sustained_256"]))
g = findings["gate22_exact_reproduction_t4"]
print()
print("== GATE 2.2 EXACT PROTOCOL REPRODUCTION (t=4) ==")
print("  mean %.3f tok/s over %d requests" % (g["native_tok_s_mean"], g["requests"]))
print("  rep1 %.3f -> rep5 %.3f (%+.2f%%)" % (
    g["native_tok_s_mean_rep1"], g["native_tok_s_mean_rep5"], g["decline_rep1_to_rep5_pct"]))
print()
print("== CONCURRENCY GENERATION CEILING (256 forced tok/stream) ==")
for spec, c in conc.items():
    print("  %4s (%d thr): %7.3f tok/s  ws=%.0fMB pf_peak=%sMB" % (
        spec, c["total_threads"], c["aggregate_gen_tok_s_mean"],
        c["total_ws_mb"], c["pf_peak_mb"]))
print()
print("== REALISTIC TASK BENCHMARK ==")
print("  %5s %8s %8s %10s %9s %9s" % ("spec", "A_gen", "B_e2e", "C_useful", "D_jobs/s", "correct%"))
for spec, t in task.items():
    print("  %5s %8.2f %8.2f %10.3f %9.4f %8.0f%%" % (
        spec, t["A_server_generation_tok_s"], t["B_client_end_to_end_tok_s"],
        t["C_useful_tok_s"], t["D_useful_jobs_per_s"],
        t["correctness"]["semantic_correct_pct"]))
