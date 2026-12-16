"""Synthetic support-ticket set for the Yaadgar benchmark.

Structure mirrors real support queues: a small set of root-cause issues,
each reported many times in different words by different customers.
That repetition is exactly what shared memory exploits — solve once,
reuse forever ("Never Solve It Twice").

Each issue has a knowledge-base article (the long context a no-memory
agent must read and reason over every time) and a canonical resolution.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Issue:
    key: str
    tags: list[str]
    kb_article: str          # long context a cold agent must process
    resolution: str
    trace: list[str]         # decision steps a solving agent takes
    reports: list[str]       # paraphrased customer reports of same issue


ISSUES: list[Issue] = [
    Issue(
        key="password-reset-loop",
        tags=["password", "reset", "loop", "email", "link", "forgot", "expired"],
        kb_article=(
            "Account recovery runbook. Password reset links expire after 30 "
            "minutes and are single-use. If a customer clicks an older link "
            "after requesting a newer one, the system invalidates the session "
            "and redirects to the login page, which looks like a loop. "
            "Corporate mail scanners that pre-fetch links also burn the "
            "single-use token before the customer clicks. Resolution path: "
            "ask the customer to request one fresh link, wait for the newest "
            "email only, open it in a private window, and complete the reset "
            "within 30 minutes. If their domain uses a link scanner, whitelist "
            "the sender domain or use the in-app reset code instead. Verify "
            "by confirming a successful login and checking the audit log for "
            "a password_changed event. Escalate to identity team only if the "
            "audit log shows token_reuse_blocked more than three times."
        ),
        resolution=(
            "Request one fresh reset link, use only the newest email, open it "
            "in a private window within 30 minutes. If a corporate mail "
            "scanner is pre-fetching links, use the in-app reset code instead."
        ),
        trace=[
            "Matched symptom: reset link redirects back to login",
            "Checked KB: links are single-use, 30-min expiry, scanners burn tokens",
            "Ruled out account lockout (no lockout event in audit log)",
            "Applied fresh-link + private-window procedure",
            "Verified password_changed event and successful login",
        ],
        reports=[
            "Password reset link keeps sending me back to the login page",
            "I click the reset email link and it loops to sign in again",
            "Forgot password flow never lets me set a new password, just loops",
            "Reset link expired immediately even though I just requested it",
            "Every password reset email link says invalid when I open it",
            "Stuck in a loop trying to reset my password from the email link",
        ],
    ),
    Issue(
        key="invoice-vat-missing",
        tags=["invoice", "vat", "tax", "billing", "pdf", "missing"],
        kb_article=(
            "Billing document runbook. VAT numbers appear on invoices only "
            "when the billing profile has a validated tax ID and the invoice "
            "was generated after validation. Invoices issued before the tax "
            "ID was added are immutable for audit reasons and cannot be "
            "regenerated with the VAT number; instead issue a credit note and "
            "a corrected invoice referencing the original. Tax ID validation "
            "against the VIES registry can take up to 24 hours for some "
            "member states; during that window invoices show 'VAT pending'. "
            "For reverse-charge B2B invoices inside the EU, the customer's "
            "VAT number and the reverse-charge note are both mandatory. "
            "Checklist: confirm tax ID on billing profile, confirm validation "
            "status, compare invoice issue date with validation date, then "
            "either re-download (post-validation invoices) or credit-and-reissue."
        ),
        resolution=(
            "Add and validate the VAT ID on the billing profile. Invoices "
            "issued before validation cannot be edited — issue a credit note "
            "plus a corrected invoice referencing the original."
        ),
        trace=[
            "Matched symptom: VAT number absent from invoice PDF",
            "Checked KB: VAT prints only if tax ID validated before issue date",
            "Confirmed invoice predates tax-ID validation",
            "Applied credit-note + corrected-invoice procedure",
            "Verified corrected invoice shows VAT and reverse-charge note",
        ],
        reports=[
            "Our VAT number is missing from the invoice PDF",
            "Invoice does not show our tax ID, finance rejected it",
            "Why is there no VAT number on this month's invoice?",
            "Billing invoice missing company tax details for VAT reclaim",
            "Downloaded invoice has no VAT ID printed on it",
            "Accounts team says invoice is invalid without our VAT number",
        ],
    ),
    Issue(
        key="webhook-401-signature",
        tags=["webhook", "401", "signature", "hmac", "secret", "verify"],
        kb_article=(
            "Webhook delivery runbook. Every webhook is signed with "
            "HMAC-SHA256 over the raw request body using the endpoint's "
            "signing secret; the signature is sent in the X-Signature header "
            "with a timestamp prefix. The most common 401 cause is verifying "
            "against a re-serialized JSON body instead of the raw bytes — "
            "key ordering and whitespace change the hash. Second cause: "
            "using the API key instead of the per-endpoint signing secret, "
            "which rotates independently. Third: clock skew beyond the "
            "5-minute tolerance on the timestamp. Debugging order: capture "
            "raw body before any JSON parsing, recompute HMAC with the "
            "endpoint secret from the dashboard, compare in constant time, "
            "then check server clock against NTP. Test events from the "
            "dashboard use the same signing path and are safe to replay."
        ),
        resolution=(
            "Verify the HMAC over the raw request body (not re-serialized "
            "JSON) using the per-endpoint signing secret, and check clock "
            "skew is under 5 minutes."
        ),
        trace=[
            "Matched symptom: webhook endpoint returns 401 on signature check",
            "Checked KB: signature is HMAC-SHA256 over raw body bytes",
            "Found handler parsing JSON before verifying (body mutated)",
            "Moved verification ahead of parsing, used endpoint secret",
            "Replayed dashboard test event: 200 OK",
        ],
        reports=[
            "Webhook signature verification fails with 401 every time",
            "Our endpoint rejects your webhooks, HMAC never matches",
            "X-Signature check failing even with the secret from dashboard",
            "Getting 401 unauthorized on webhook deliveries since deploy",
            "Signature mismatch on payment webhooks, events being dropped",
            "Cannot verify webhook authenticity, hash always different",
        ],
    ),
    Issue(
        key="slow-dashboard-query",
        tags=["dashboard", "slow", "loading", "timeout", "report", "query"],
        kb_article=(
            "Performance runbook for analytics dashboards. Report queries "
            "scan the events table; accounts with more than roughly two "
            "million events in the selected range need the date range "
            "narrowed or the pre-aggregated daily rollup enabled. The "
            "default 'last 12 months, all events' view is the usual culprit. "
            "Rollups are enabled per workspace in Settings > Analytics and "
            "backfill within an hour; numbers then match the raw query to "
            "within rounding. A second cause is a filter on a high-cardinality "
            "custom property without an index; support can request indexing "
            "for named properties. Timeouts at exactly 30 seconds indicate "
            "the gateway limit, not the query itself. Always confirm with "
            "the query inspector link before escalating to the data team."
        ),
        resolution=(
            "Enable the daily rollup in Settings > Analytics (or narrow the "
            "date range); for high-cardinality custom-property filters, "
            "request an index for that property."
        ),
        trace=[
            "Matched symptom: dashboard report times out at 30 seconds",
            "Checked KB: >2M events in range needs rollup or narrower range",
            "Confirmed 12-month all-events view on a large workspace",
            "Enabled daily rollup, waited for backfill",
            "Report loads in under 2 seconds, numbers match raw query",
        ],
        reports=[
            "Analytics dashboard takes forever and then times out",
            "Report page loading spinner for 30 seconds then error",
            "Dashboard is extremely slow since our data grew",
            "Custom report never finishes loading, gateway timeout",
            "Why does the overview dashboard take minutes to load?",
            "Queries on the dashboard keep timing out for our workspace",
        ],
    ),
    Issue(
        key="mobile-push-not-arriving",
        tags=["push", "notification", "mobile", "android", "ios", "alerts"],
        kb_article=(
            "Mobile push runbook. Push tokens rotate when the app is "
            "reinstalled, the OS is upgraded, or the user restores a backup "
            "to a new device; the old token silently stops delivering. The "
            "app re-registers on next foreground launch, so ask the user to "
            "open the app once while online. On Android, battery-optimization "
            "modes on some OEM skins kill the background listener; exempting "
            "the app from battery optimization restores delivery. On iOS, "
            "Focus modes and notification summary can delay alerts without "
            "any delivery failure on our side. Check the delivery log first: "
            "'invalid_token' means rotation, 'delivered' with no user-visible "
            "alert means OS-level suppression. Never ask users to reinstall "
            "as a first step; it destroys local data and rarely helps."
        ),
        resolution=(
            "Open the app once while online to re-register the rotated push "
            "token; on Android also exempt the app from battery optimization. "
            "Check the delivery log to distinguish token rotation from OS "
            "suppression."
        ),
        trace=[
            "Matched symptom: push notifications stopped arriving",
            "Checked delivery log: invalid_token after device restore",
            "KB: tokens rotate on reinstall/restore, re-register on launch",
            "User opened app online, token refreshed",
            "Test push delivered; advised Android battery exemption",
        ],
        reports=[
            "Push notifications stopped arriving on my phone",
            "Mobile alerts not coming through since I got a new phone",
            "App notifications silent even though they are enabled",
            "No push alerts on Android anymore, email works fine",
            "Notifications only appear when I open the app manually",
            "Team members get push alerts but mine never arrive",
        ],
    ),
    Issue(
        key="csv-import-encoding",
        tags=["csv", "import", "encoding", "characters", "utf8", "garbled"],
        kb_article=(
            "Data import runbook. The importer expects UTF-8. Files exported "
            "from Excel on Windows are often Windows-1252, which garbles "
            "accented characters, curly quotes and currency symbols, and "
            "can split rows when a field contains an unquoted comma. The "
            "import preview shows replacement characters as a warning sign. "
            "Fix: re-save as 'CSV UTF-8' in Excel, or convert with any text "
            "editor, then re-import; duplicate detection on the external ID "
            "column makes re-importing the same file safe. Semicolon-delimited "
            "files from European locales are auto-detected only when the "
            "header row contains no commas at all. Row-level errors are "
            "reported with line numbers in the import report; a file that "
            "fails entirely usually has a BOM or a merged title row above "
            "the header."
        ),
        resolution=(
            "Re-save the file as CSV UTF-8 (Excel's default Windows-1252 "
            "garbles accents) and re-import — external-ID duplicate "
            "detection makes re-import safe."
        ),
        trace=[
            "Matched symptom: imported names show garbled characters",
            "Checked KB: importer expects UTF-8, Excel defaults to 1252",
            "Confirmed replacement characters in import preview",
            "Re-saved as CSV UTF-8 and re-imported",
            "Accents render correctly, no duplicates created",
        ],
        reports=[
            "Imported customer names have garbled accented characters",
            "CSV import mangles special characters like é and ñ",
            "Names with accents turn into weird symbols after import",
            "Excel CSV upload shows broken characters in the preview",
            "Import worked but all the ü and ö characters are corrupted",
            "Currency symbols and curly quotes garbled after CSV import",
        ],
    ),
    Issue(
        key="sso-saml-redirect",
        tags=["sso", "saml", "okta", "redirect", "acs", "idp", "authenticating", "enterprise", "sign"],
        kb_article=(
            "Enterprise SSO runbook. SAML login failures with a redirect "
            "error are usually an ACS URL mismatch: the identity provider "
            "must post the assertion to the exact Assertion Consumer Service "
            "URL shown in workspace settings, including the workspace slug. "
            "A trailing slash difference is enough to fail validation. "
            "Second cause: the IdP signing certificate was rotated but the "
            "new certificate was not uploaded; assertions then fail signature "
            "validation and the user sees a generic error. Third: NameID "
            "format must be emailAddress and the email attribute must match "
            "the invited user's address exactly, including case on some IdPs. "
            "Debugging order: compare ACS URL character by character, check "
            "certificate fingerprint and expiry, then inspect the NameID in "
            "a captured assertion. Changes take effect immediately; no cache "
            "to clear."
        ),
        resolution=(
            "Match the ACS URL in the IdP exactly to the one in workspace "
            "settings (including slug, no trailing slash), upload the "
            "current signing certificate, and set NameID format to "
            "emailAddress."
        ),
        trace=[
            "Matched symptom: SAML SSO fails with redirect error",
            "Checked KB: ACS URL mismatch is the top cause",
            "Found trailing slash in IdP ACS URL vs workspace settings",
            "Corrected ACS URL, verified certificate fingerprint",
            "Test user completed SSO login successfully",
        ],
        reports=[
            "SSO login fails with a redirect error after Okta",
            "SAML single sign-on broken for our whole workspace",
            "Users bounce back to login after authenticating with IdP",
            "Okta SSO stopped working, assertion error on return",
            "Enterprise login redirect loop with SAML enabled",
            "New hires cannot sign in through SSO, generic error page",
        ],
    ),
    Issue(
        key="api-rate-limit-429",
        tags=["api", "rate", "limit", "429", "throttle", "quota"],
        kb_article=(
            "API limits runbook. The default limit is 600 requests per "
            "minute per API key, with a burst allowance; exceeding it "
            "returns HTTP 429 with a Retry-After header. The usual cause is "
            "a retry loop without backoff turning a brief spike into a "
            "self-inflicted denial of service, followed by multiple services "
            "sharing one key so their combined traffic trips the limit. "
            "Bulk sync jobs should use the batch endpoints, which count as "
            "one request per hundred records. Limit increases are available "
            "on paid plans after a usage review; support can grant a "
            "temporary doubling for migrations. Always check the "
            "X-RateLimit-Remaining header trend before requesting an "
            "increase, and recommend per-service keys so one noisy service "
            "cannot starve the others."
        ),
        resolution=(
            "Add exponential backoff honoring Retry-After, give each service "
            "its own API key, and move bulk sync to the batch endpoints. "
            "Request a limit increase only after checking usage headers."
        ),
        trace=[
            "Matched symptom: API returns 429 during nightly sync",
            "Checked KB: 600 req/min per key, shared keys combine traffic",
            "Found three services sharing one key plus retry loop, no backoff",
            "Split keys per service, added backoff, moved sync to batch API",
            "Sync completes with zero 429s, headroom in rate-limit headers",
        ],
        reports=[
            "API keeps returning 429 rate limit errors during sync",
            "Getting throttled by the API even though usage looks low",
            "429 Too Many Requests breaking our integration at night",
            "Rate limit hit constantly since we added a second service",
            "Our API calls fail with quota errors every few minutes",
            "Integration randomly throttled, Retry-After keeps growing",
        ],
    ),
]


@dataclass
class Ticket:
    ticket_id: int
    text: str
    issue_key: str  # ground truth, for scoring the benchmark only


def build_tickets() -> list[Ticket]:
    """All reports, interleaved so repeats arrive over time like a queue."""
    tickets: list[Ticket] = []
    max_reports = max(len(issue.reports) for issue in ISSUES)
    tid = 0
    for round_no in range(max_reports):
        for issue in ISSUES:
            if round_no < len(issue.reports):
                tickets.append(Ticket(tid, issue.reports[round_no], issue.key))
                tid += 1
    return tickets


ISSUE_BY_KEY = {issue.key: issue for issue in ISSUES}
