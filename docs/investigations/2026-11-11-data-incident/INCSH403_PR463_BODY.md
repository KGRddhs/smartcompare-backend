## What

At comparison time the live price path asks each Shopify shop of the category for its catalogue. When a shop refuses that request (an HTTP 403, a 429, or a challenge), the path today remembers it for 30 minutes and then asks again at a later comparison, and a comparison of two products asks each shop twice at the same moment. The project's rule is that a refusal ends our requests to that host.

This pull request adds a host stop: one refusal stops every live request to that host for a set time, across comparisons and processes. Nothing retries, nothing uses another address, and nothing changes how the client looks. It is dark: one new switch, default off. With it off nothing changes.

## Change

- `app/services/host_stop.py` (new leaf module):
  - `ENABLE_HOST_STOP_AFTER_REFUSAL` (default off, read per call). Off: each helper is one environment read and a return, and the request sites read nothing from the response.
  - `observe` / `observe_response`: a 403, a 429, or a response carrying the header `cf-mitigated: challenge` (name and value in any case, also inside a merged value) writes a stop for the host. A 503 never does, whatever its body or headers. The body is never read, so a page that only holds a wall phrase is no stop; a 404, a 500, a timeout or a fetch error writes nothing. The key is `host_stop:<host>` (the host in lower case with one leading `www.` stripped; a subdomain and its apex are different hosts), its value the deadline, in the shared cache and in the process memory. One line `[HOST_STOP] stopped host=<host> reason=<refused|throttled|challenge> status=<n> hours=<n>` per stop; a host this process already holds stopped is not written or logged again.
  - `admit`: False while the stop lives (it reads the process memory again after its own cache read); then no request is sent and `[HOST_STOP] skip host=<host>` is written at most once per comparison and host (outside a comparison, once per process, host and hour).
  - `HOST_STOP_HOURS` (default 24; unset, not a number, zero, negative or above 168 mean 24; never under 60 seconds, so a stop always ends). A 429 gets the full lifetime.
  - The cache calls run off the event loop (`run_redis_offloop_pool`). With the cache down, a host this process has not seen refuse is asked as before (fail open); a host this process saw refuse stays stopped until its deadline.
- `app/services/price_service.py`: the stop is asked as the last thing before the request and written after the answer at the catalogue read (`_fetch_shopify_catalog`, after its catalogue cache read, so a cached catalogue costs nothing extra) and at its `/meta.json`; it is only read at the two generic page fetchers (`curl_fetch_html`, `curl_fetch_html_same_site`, including its same-site redirect hop), which never write one.
- `app/services/shopify_pdp_service.py`: at the product-page fetch (`_fetch_once`) the stop is asked before the per-domain wait and again after it, as the last thing before each request (every redirect hop and the 503 retry too), so a fetch queued behind the wait never goes to a host that was stopped meanwhile; the answer is observed there.
- `app/services/structured_comparison_service.py`: one line in `_init_provider_attempts` binds the stop's per-comparison scope, beside INC-SH1's.
- `CLAUDE.md`: one entry for the unit.

## Tests

- `tests/test_inc_sh403_host_stop.py` (new): 106 tests: 44 failed at main and passed on the first build; with the fix round's rows, 27 failed on the first build, each on an assertion; all 106 pass now. They cover the module alone (the switch's off spellings, the lifetime rule and its cap, the key, which answers stop and which do not, the header in any case and merged, wall pages answered 200, 404 and 503, the cache failing on read and on write, the two lines), the catalogue read and its `/meta.json`, the product-page path with the real per-domain wait (fetches queued behind it, its 503 retry and a redirect hop while a stop lands), the two page fetchers, the switch off equal to main at all five sites and reading nothing from the response, INC-SH1's switch on as well, the bind, and no retry and no other address after a refusal.
- The seven neighbour files pass unchanged (the pinned cache calls of the catalogue read, INC-SH1's file, the redirect and address checks, the live robots file, a product-page adapter), and so does INC-X1's file. On the head these nine files pass: 879 tests, and no test tried to reach the network.
- Twenty changed versions of the first build and seventeen of the fix round each fail at least one test.
- A wider set of 422 test files (before the fix round): 24,414 tests pass; 12 fail on the build machine only and fail the same way without this change (ten checks of Windows line ends in files this unit does not touch, and two tests of `tests/test_page_scraping.py`).
- One adversary read the built code twice. Its first read found two faults, both fixed here: fetches queued behind the per-domain wait still went out after a stop, and a wall phrase in a 404, 200 or 503 page stopped a working host. Its re-read of the fix: sound, with the limits below. With the switch off the built code and main agree in 504 runs (requests and their arguments, cache calls, response reads, log lines, return values).

## Limits

- Requests already in flight when the first refusal arrives (sent, or handed to the thread pool) are not recalled: the first refusal of a host can be one answer per request in flight.
- Redirects that the HTTP library follows itself are not checked: a refusal behind one stops the host that was asked, not the one that refused.
- A wall page answered with 200 or 404 without the `cf-mitigated` header is not a stop.
- With the switch on, each request to a host that is not stopped costs one cache read (two on the product-feed path: before and after its wait).
- A trailing dot or a Unicode spelling of a host gets a key of its own; a deadline already in the key is kept as it is.
- This is the first stage: the other adapters and request routes, and hosts that time out every time, are a later unit.
- It does not bring the missing prices of those shops back; it stops asking them.
- Lifting one host's stop early means removing its key and restarting the web process (its memory). Unsetting the switch lifts every stop at once.

## Rollout

- The merge deploys the web service only: none of the changed files is in a job's watch patterns (the price warmer watches its own script only).
- Dark at the merge: the switch is unset. Its window sets it on the web service; the price warmer runs the same price path and needs the switch too before it is ever turned on.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

