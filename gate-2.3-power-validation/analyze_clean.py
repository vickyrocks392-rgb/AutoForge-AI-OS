import json, statistics, os

os.chdir(os.path.dirname(os.path.abspath(__file__)))

def L(p):
    return json.load(open(p, encoding='utf-8-sig'))

runs = {}
for tag in ('CLEAN1', 'CLEAN2', 'CLEAN3'):
    runs[tag] = L('clean_%s.json' % tag)

allrows = []
for tag, rows in runs.items():
    for r in rows:
        r = dict(r)
        r['run'] = tag
        allrows.append(r)

native = [r['predicted_per_second'] for r in allrows]

def stats(v):
    return {
        'n': len(v),
        'mean': round(statistics.mean(v), 4),
        'median': round(statistics.median(v), 4),
        'stdev': round(statistics.stdev(v), 4),
        'min': round(min(v), 4),
        'max': round(max(v), 4),
        'cv_percent': round(100 * statistics.stdev(v) / statistics.mean(v), 3),
    }

per_run = {tag: stats([r['predicted_per_second'] for r in rows]) for tag, rows in runs.items()}

rep_means = {}
for tag, rows in runs.items():
    rm = []
    for i in range(1, 6):
        sel = [r['predicted_per_second'] for r in rows if r['rep'] == i]
        rm.append(round(statistics.mean(sel), 4))
    rep_means[tag] = rm

# decay analysis: rep1 -> rep5 within each run
decay = {}
for tag, rm in rep_means.items():
    decay[tag] = {
        'rep1_mean': rm[0],
        'rep5_mean': rm[-1],
        'abs_change': round(rm[-1] - rm[0], 4),
        'pct_change': round(100 * (rm[-1] / rm[0] - 1), 3),
    }

# pooled rep1 vs rep5
r1 = [r['predicted_per_second'] for r in allrows if r['rep'] == 1]
r5 = [r['predicted_per_second'] for r in allrows if r['rep'] == 5]
pooled_decay = {
    'rep1_mean': round(statistics.mean(r1), 4),
    'rep5_mean': round(statistics.mean(r5), 4),
    'pct_change': round(100 * (statistics.mean(r5) / statistics.mean(r1) - 1), 3),
    'rep1_stdev': round(statistics.stdev(r1), 4),
    'rep5_stdev': round(statistics.stdev(r5), 4),
}

# monotonicity test: number of consecutive decreases within run
nonmono = 0
for tag, rm in rep_means.items():
    for i in range(len(rm) - 1):
        if rm[i + 1] < rm[i]:
            nonmono += 1

# per-prompt stats (token counts must be identical to Gate 2.2)
by_prompt = {}
for r in allrows:
    by_prompt.setdefault(r['id'], []).append(r)
prompt_tbl = {}
for k, v in by_prompt.items():
    prompt_tbl[k] = {
        'n': len(v),
        'pred_n_values': sorted(set(x['predicted_n'] for x in v)),
        'gen_tok_s': stats([x['predicted_per_second'] for x in v]),
        'prompt_tok_s': stats([x['prompt_per_second'] for x in v]),
        'mean_client_wall_tok_s': round(statistics.mean(x['client_wall_tok_s'] for x in v), 4),
    }

# comparison targets
GATE22 = {'A_execution_log': 58.63334059269932, 'B_workflow_metadata': 59.118736698284245,
          'C_test_failure': 62.646127686232404, 'D_escalation': 57.22773255919819}
recon = {'overall_mean': 46.474, 'run2_mean': 43.417}

cmp_tbl = {}
for k, v in prompt_tbl.items():
    cmp_tbl[k] = {
        'gate22_recorded': GATE22[k],
        'current_mean': v['gen_tok_s']['mean'],
        'ratio_current_to_gate22': round(v['gen_tok_s']['mean'] / GATE22[k], 4),
    }

out = {
    'metric': 'llama.cpp timings.predicted_per_second (generation-only tok/s)',
    'protocol': 'gate22_exact.ps1 verbatim; 4 threads, 1 slot, ctx 2048, temp 0, seed 42, n_predict unlimited by server default, cache_prompt true, 2 warmup requests, 5 reps x 4 prompts x 3 runs = 60 measured requests',
    'power_state': {'scheme': 'High performance (8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c)', 'BatteryStatus': 2, 'interpretation': 'AC / charging mains', 'charge_pct': [90, 92, 93]},
    'pooled': stats(native),
    'per_run': per_run,
    'rep_means': rep_means,
    'decay_per_run': decay,
    'pooled_decay_rep1_to_rep5': pooled_decay,
    'monotonic_decrease_steps': nonmono,
    'monotonic_decrease_steps_possible': 12,
    'by_prompt': prompt_tbl,
    'comparison_vs_gate22': cmp_tbl,
    'comparison_vs_reconciliation': {
        'reconciliation_run1_mean': recon['overall_mean'],
        'reconciliation_run2_mean': recon['run2_mean'],
        'current_pooled_mean': round(statistics.mean(native), 4),
        'current_vs_recon_run1_ratio': round(statistics.mean(native) / recon['overall_mean'], 4),
    },
    'thermal': {'CLEAN1': {'pre_C': 63.05, 'post_C': 73.05}, 'CLEAN2': {'pre_C': 43.05, 'post_C': 52.05}, 'CLEAN3': {'pre_C': 52.05, 'post_C': 63.05}},
}

json.dump(out, open('analysis_clean.json', 'w'), indent=1)
print('POOLED:', json.dumps(out['pooled']))
print('PER RUN:', json.dumps(per_run))
print('REP MEANS:', json.dumps(rep_means))
print('POOLED DECAY:', json.dumps(pooled_decay))
print('NON-MONOTONIC STEPS: %d of 12 possible' % nonmono)
print('THERMAL:', json.dumps(out['thermal']))
print('VS GATE22:', json.dumps(cmp_tbl, indent=1))
print('VS RECON:', json.dumps(out['comparison_vs_reconciliation']))
