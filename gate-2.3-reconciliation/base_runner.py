#!/usr/bin/env python3
"""Minimal Windows llama.cpp worker-pool runner for Gate 2.3-final.

Runs on the HP. All listeners bind to 127.0.0.1. The runner records raw
responses and observed timings; it does not decide semantic correctness.
"""
from __future__ import annotations
import argparse, base64, csv, json, os, re, socket, subprocess, threading, time
import urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

KEY = "gate23-final-loopback"

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def powershell(script, timeout=30):
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    p = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors="replace")[:2000])
    return p.stdout.decode("utf-8-sig", errors="replace")

def ps_json(script, timeout=30):
    text = powershell(script, timeout)
    a, b = text.find("{"), text.rfind("}")
    if a >= 0 and b > a:
        return json.loads(text[a:b+1])
    a, b = text.find("["), text.rfind("]")
    if a >= 0 and b > a:
        return json.loads(text[a:b+1])
    return None

def quote(value):
    return '"' + str(value).replace('"', '\\"') + '"'

class Pool:
    def __init__(self, lab, server, model, schema, alias, count, base_port, threads=1, context=2048):
        self.lab, self.server, self.model, self.schema = lab, server, model, schema
        self.alias, self.count, self.base_port = alias, count, base_port
        self.threads, self.context, self.procs, self.pids = threads, context, [], {}
        self.log_dir = lab / "logs"; self.log_dir.mkdir(parents=True, exist_ok=True)
        self.telemetry_path = lab / "gate-2.3-final-system-telemetry-raw.csv"
        self.batch_path = lab / "gate-2.3-final-batch-metadata.jsonl"
    def launch(self):
        for wid in range(1, self.count + 1):
            port = self.base_port + wid - 1
            log = self.log_dir / f"{self.alias}-w{wid:02d}.log"
            err = self.log_dir / f"{self.alias}-w{wid:02d}.err.log"
            args = [self.server, "-m", self.model, "--host", "127.0.0.1", "--port", str(port),
                    "--alias", self.alias, "-c", str(self.context), "-t", str(self.threads), "-tb", str(self.threads),
                    "-np", "1", "-cb", "--no-warmup", "--no-cache-prompt", "--flash-attn", "off",
                    "--api-key", KEY, "--seed", "42", "--temp", "0", "--top-k", "1", "--metrics"]
            lf, ef = log.open("w", encoding="utf-8"), err.open("w", encoding="utf-8")
            proc = subprocess.Popen(args, stdout=lf, stderr=ef, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            self.procs.append(proc); self.pids[wid] = proc.pid
            deadline = time.time() + 120
            while time.time() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"worker {wid} exited during startup; see {err}")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                        if r.status == 200: break
                except Exception: time.sleep(0.5)
            else: raise RuntimeError(f"worker {wid} health timeout; see {err}")
            print(f"HEALTHY alias={self.alias} worker={wid} pid={proc.pid} port={port}", flush=True)
    def stop(self):
        for proc in self.procs:
            try:
                if proc.poll() is None: proc.terminate()
            except Exception: pass
        deadline = time.time() + 15
        while time.time() < deadline and any(p.poll() is None for p in self.procs):
            time.sleep(0.25)
        for proc in self.procs:
            if proc.poll() is None:
                try: proc.kill()
                except Exception: pass
        for proc in self.procs:
            try: proc.wait(timeout=5)
            except Exception: pass
        self.procs.clear(); self.pids.clear()
    def telemetry(self, stop, phase):
        path = self.telemetry_path
        fields = ["timestamp", "run_id", "phase", "configuration", "workers", "system_cpu_pct", "ram_total_gb", "ram_used_gb", "ram_available_gb", "worker_ws_total_mb", "worker_count", "pagefile_allocated_mb", "pagefile_used_mb", "thermal", "throttling", "process_stability"]
        exists = path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            if not exists: writer.writeheader()
            while not stop.wait(2):
                try:
                    ids = ",".join(str(x) for x in self.pids.values())
                    script = "$os=Get-CimInstance Win32_OperatingSystem; $cpu=(Get-Counter '\\Processor(_Total)\\% Processor Time').CounterSamples.CookedValue; $pf=Get-CimInstance Win32_PageFileUsage; $p=@(Get-Process -Name llama-server -ErrorAction SilentlyContinue|Where-Object {$_.Id -in @(" + ids + ")}); $ws=@($p|Measure-Object WorkingSet64 -Sum).Sum; [pscustomobject]@{ts=(Get-Date).ToUniversalTime().ToString('o');cpu=$cpu;ram_total=$os.TotalVisibleMemorySize/1MB;ram_used=($os.TotalVisibleMemorySize-$os.FreePhysicalMemory)/1MB;ram_available=$os.FreePhysicalMemory/1MB;ws=$ws/1MB;count=@($p).Count;pf_alloc=($pf|Measure-Object AllocatedBaseSize -Sum).Sum;pf_used=($pf|Measure-Object CurrentUsage -Sum).Sum}|ConvertTo-Json -Compress"
                    item = ps_json(script, 30) or {}
                    writer.writerow({"timestamp": item.get("ts", now()), "run_id": self.run_id, "phase": phase, "configuration": self.alias, "workers": self.count, "system_cpu_pct": item.get("cpu"), "ram_total_gb": item.get("ram_total"), "ram_used_gb": item.get("ram_used"), "ram_available_gb": item.get("ram_available"), "worker_ws_total_mb": item.get("ws"), "worker_count": item.get("count"), "pagefile_allocated_mb": item.get("pf_alloc"), "pagefile_used_mb": item.get("pf_used"), "thermal": "NOT OBSERVABLE", "throttling": "NOT OBSERVABLE", "process_stability": f"llama_server_count={item.get('count')}/{self.count}"})
                    f.flush()
                except Exception as exc:
                    writer.writerow({"timestamp": now(), "run_id": self.run_id, "phase": phase, "configuration": self.alias, "workers": self.count, "process_stability": "telemetry_error=" + str(exc)[:120]})
                    f.flush()

    def request(self, wid, job, phase):
        port = self.base_port + wid - 1
        rec = {"experiment": "gate-2.3-final", "run_id": self.run_id, "configuration": self.alias, "model_path": self.model, "workers": self.count, "phase": phase, "job_id": job["job_id"], "worker_id": wid, "task_class": job["task_class"], "request_start": now(), "first_token": None, "completion": None, "ttft_ms": None, "latency_ms": None, "input_tokens": None, "output_tokens": 0, "timings": {}, "raw_response": "", "transport_error": None, "timeout": False, "http_status": None, "finish_reason": None}
        payload = {"model": self.alias, "messages": [{"role": "system", "content": job["system_prompt"]}, {"role": "user", "content": job["input"]}], "temperature": 0, "seed": 42, "top_k": 1, "max_tokens": int(job.get("max_output_tokens", 48)), "stream": True, "cache_prompt": False}
        started = time.perf_counter(); pieces = []
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=json.dumps(payload, separators=(",", ":")).encode(), headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
            with urllib.request.urlopen(req, timeout=int(job.get("timeout_seconds", 120))) as response:
                rec["http_status"] = response.status
                for line in response:
                    text = line.decode(errors="replace").strip()
                    if not text.startswith("data:"): continue
                    data = text[5:].strip()
                    if data == "[DONE]": break
                    try: event = json.loads(data)
                    except Exception: continue
                    choices = event.get("choices") or []
                    if choices:
                        piece = (choices[0].get("delta") or {}).get("content")
                        if piece:
                            if rec["first_token"] is None:
                                rec["first_token"] = now(); rec["ttft_ms"] = (time.perf_counter() - started) * 1000
                            pieces.append(piece)
                        if choices[0].get("finish_reason"): rec["finish_reason"] = choices[0]["finish_reason"]
                    if event.get("usage"):
                        rec["input_tokens"] = event["usage"].get("prompt_tokens", rec["input_tokens"]); rec["output_tokens"] = event["usage"].get("completion_tokens", rec["output_tokens"])
                    if event.get("timings"):
                        rec["timings"] = event["timings"]; rec["input_tokens"] = event["timings"].get("prompt_n", rec["input_tokens"]); rec["output_tokens"] = event["timings"].get("predicted_n", rec["output_tokens"])
            rec["raw_response"] = "".join(pieces)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode(errors="replace")
            except Exception:
                body = ""
            rec["http_status"] = exc.code
            rec["transport_error"] = "HTTPError: " + str(exc) + "; body=" + body[:2000]
        except socket.timeout as exc:
            rec["timeout"] = True; rec["transport_error"] = "TimeoutError: " + str(exc)
        except Exception as exc:
            rec["transport_error"] = type(exc).__name__ + ": " + str(exc)
        rec["completion"] = now(); rec["latency_ms"] = (time.perf_counter() - started) * 1000
        return rec

    def run_batch(self, jobs, phase, output):
        import concurrent.futures
        buckets = {wid: [] for wid in self.pids}
        for index, job in enumerate(jobs):
            buckets[index % self.count + 1].append(job)
        barrier = threading.Barrier(self.count)
        lock = threading.Lock(); done = 0
        def run_one(wid, items):
            nonlocal done
            barrier.wait()
            for job in items:
                record = self.request(wid, job, phase)
                with lock, output.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"); stream.flush()
                    done += 1
                    if done % 10 == 0 or done == len(jobs): print(f"PROGRESS phase={phase} completed={done}/{len(jobs)}", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.count) as pool:
            futures = [pool.submit(run_one, wid, items) for wid, items in buckets.items()]
            for future in futures: future.result()

    def timed(self, jobs, phase, output):
        stop = threading.Event(); thread = threading.Thread(target=self.telemetry, args=(stop, phase), daemon=True); thread.start()
        started = time.perf_counter(); self.run_batch(jobs, phase, output); elapsed = time.perf_counter() - started
        with self.batch_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"run_id": self.run_id, "configuration": self.alias, "workers": self.count, "model_path": self.model, "phase": phase, "jobs": len(jobs), "elapsed_seconds": elapsed}) + "\n")
        stop.set(); thread.join(timeout=10)
        return elapsed

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab", required=True); ap.add_argument("--server", required=True); ap.add_argument("--models", required=True, help="comma-separated alias=path")
    ap.add_argument("--manifest", required=True); ap.add_argument("--schema", required=True); ap.add_argument("--run-id", required=True)
    ap.add_argument("--configs", required=True, help="comma-separated alias:workers, e.g. q05b-1:1")
    ap.add_argument("--primary-jobs", type=int, default=40); ap.add_argument("--soak-seconds", type=int, default=0); ap.add_argument("--base-port", type=int, default=19300)
    args = ap.parse_args()
    lab = Path(args.lab); lab.mkdir(parents=True, exist_ok=True); (lab / "logs").mkdir(exist_ok=True)
    models = dict(item.split("=", 1) for item in args.models.split(",") if item)
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8")); jobs = manifest["jobs"]
    output = lab / "gate-2.3-final-raw-results.jsonl"
    telemetry = lab / "gate-2.3-final-system-telemetry-raw.csv"
    batch = lab / "gate-2.3-final-batch-metadata.jsonl"
    for path in (output, telemetry, batch):
        if path.exists(): path.unlink()
    for spec in [x for x in args.configs.split(",") if x]:
        alias, count_text = spec.split(":"); count = int(count_text)
        pool = Pool(lab, args.server, models[alias], args.schema, alias, count, args.base_port)
        pool.run_id = args.run_id
        print(f"CONFIG_START configuration={alias} workers={count} timestamp={now()}", flush=True)
        try:
            pool.launch(); pool.timed(jobs[:min(args.primary_jobs, len(jobs))], "primary", output)
            if args.soak_seconds > 0:
                deadline = time.time() + args.soak_seconds; offset = 0
                while time.time() < deadline:
                    batch = jobs[offset % len(jobs):] + jobs[:offset % len(jobs)]
                    count_jobs = min(len(jobs), max(20, count * 4))
                    pool.timed(batch[:count_jobs], "soak", output); offset += count_jobs
        finally:
            pool.stop()
        print(f"CONFIG_DONE configuration={alias} workers={count} timestamp={now()}", flush=True)
    (lab / "gate-2.3-final-harness-complete.json").write_text(json.dumps({"run_id": args.run_id, "completed_at": now(), "raw_count": sum(1 for _ in output.open(encoding="utf-8"))}, indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()

