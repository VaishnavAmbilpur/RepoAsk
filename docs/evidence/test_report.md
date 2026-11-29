# End-to-End Local Verification Report

| ID | Check | Status | Detail |
|---|---|---|---|
| T1 | GET /healthz | PASS | status=200 |
| T2 | GET /readyz | PASS | status=200 checks=['db', 'db_persistent', 'api_key_present', 'git_available'] |
| T3 | X-Request-ID header | PASS | id=1e8cfba0 |
| T4 | GET /api/v1/repos | PASS | repos=['fixtures/fastapi_service', 'fixtures/express_api'] |
| T5 | POST /ask lookup SSE | PASS | nodes=['route', 'retrieve', 'grade', 'synthesize', 'check', 'verify'] events=31 |
| T6 | Citations valid in fixture | PASS | citations=[{'path': 'app/config.py', 'start_line': 1, 'end_line': 6}] |
| T7 | Repeated ask cached:true | PASS | done=[{'conversation_id': 'fix_fastapi_service', 'cached': True, 'request_id': 'd33ddb73'}] |
| T8 | Unanswerable abstains | PASS | cits=0 |
| T13 | Unknown repo 404 REPO_NOT_FOUND | PASS | code=REPO_NOT_FOUND |
| T14 | Invalid URLs rejected (URL_INVALID) | PASS | tested=3 |
| T15 | CORS allow vs reject | PASS | allowed=http://localhost:5173 |
| T21 | 20 concurrent cached asks | PASS | p95=1496.1ms (local, fake LLM, not production) |
| T9 | Budget 0 -> degraded LLM_BUDGET | PASS | done=[{'conversation_id': 'fix_fastapi_service', 'verified_files_count': 5, 'request_id': '9ae64fff', 'degraded': True, 'degraded_reason': 'LLM_BUDGET', 'limit_reason': 'site_daily'}] |
| T10 | IP daily limit=2 -> 3rd degraded ip_daily | PASS | done=[{'conversation_id': 'fix_fastapi_service', 'verified_files_count': 5, 'request_id': '1049e861', 'degraded': True, 'degraded_reason': 'RATE_LIMITED', 'limit_reason': 'ip_daily'}] |
| T11 | Admin token bypasses IP limit | PASS | done=[{'conversation_id': 'fix_fastapi_service', 'verified_files_count': 1, 'request_id': '432404d9'}] |
| T12 | Rate limit 5/hr -> 429 with retry_after | PASS | status=429 |
| T16 | Prod without Turso exits non-zero | PASS | rc=1 |
| T17 | Old schema migrated and purged | PASS | purged old1 |
| T18 | Forced LLM failure -> degraded + logged | PASS | done=[{'conversation_id': 'fix_fastapi_service', 'verified_files_count': 5, 'request_id': '477a720f', 'degraded': True, 'degraded_reason': 'LLM_QUOTA'}] |
| T19 | Injection prompt wrapped in <repo_context> | PASS | verified |
| T20 | Frontend npm test | PASS | rc=0 |
