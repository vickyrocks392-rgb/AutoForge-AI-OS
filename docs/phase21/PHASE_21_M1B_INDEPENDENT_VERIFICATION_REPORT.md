# PHASE 21 — M1b INDEPENDENT VERIFICATION REPORT

**Date:** November 29, 2026  
**Scope:** Verification of M1b deliverables against Gate 0.1 Freeze & M1b Internal Acceptance Gate.

---

## 1. Verification Results

| Gate Area | Verification Method | Result |
|---|---|---|
| Shared projection fixtures (8 scenarios, Python) | `test_m1b_shared_projection_fixtures_python` | **PASS** |
| Single-DB WAL snapshot + replay equivalence | `test_m1b_snapshot_watermark_plus_replay_equivalence` | **PASS** |
| SSE retention boundaries (`C < min_ret - 1`, `==`, `> max_ret`) & mismatch `400` | `test_m1b_sse_retention_boundaries_and_cursor_mismatch` | **PASS** |
| Subscriber `QueueFull` backpressure -> `resync_required` | `test_m1b_subscriber_backpressure_overflow` | **PASS** |
| Async `202` (`< 200ms`), non-blocking `/status` (`< 50ms`), cooperative cancel & PGID termination | `test_m1b_async_202_and_cooperative_cancellation_with_subprocess` | **PASS** |
| Security (`401` auth, `403` Host/Origin, no `*` CORS, 11-directive CSP, `413` size limit, `403` path traversal) | `test_m1b_security_auth_cors_host_origin_csp_and_traversal` | **PASS** |
| Existing API regression compatibility (`create_server()`) | `pytest apps/api/tests/ -q` | **84 passed, 0 failed** |

---

## 2. Live MLX Smoke Test Observation

- Attempted read-only attach to `http://127.0.0.1:19801/v1` (`mlx-community/Qwen3-Coder-30B-A3B-Instruct-4bit-dwq-v2`).
- Result: `ProviderUnavailableError: Provider endpoint http://127.0.0.1:19801/v1 unreachable: <urlopen error [Errno 61] Connection refused>`.
- Per ATTACH-ONLY policy, MLX was not started or modified. Live MLX smoke test remains pending an active MLX server on `:19801`.
