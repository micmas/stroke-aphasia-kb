# The review portal

## Start with one finding

Choose **Drafts**, then choose what you want to review: lesion–behaviour mapping,
recovery/prediction, treatment/rehabilitation, language/communication, other
cognitive functions, or brain networks/methods. Topics can overlap. **Browse all
papers** retains every paper, including those whose topic is unclear.

Within a topic, papers whose titles directly match it and whose recorded
population is stroke come first, followed by matching findings in broader papers.
Mixed/non-stroke samples and unknown populations remain available with an
applicability note. Reasons appear beside each paper; ties are alphabetical.
This is metadata-based relevance, not citation impact, scientific importance,
evidence quality or approval readiness. Sample size, extractor confidence,
positive/null results and duplicated findings do not raise priority. **Paper A–Z**
restores alphabetical order.

The queue shows ten papers at a time. Open a paper to review its findings (25 per
page); all its findings remain available even when it spans several topics.
**Change topic** returns to the topic chooser. Search by paper, title, behaviour
or assessment; filters separate unclear outcome definitions, missing measurements
and high extractor confidence. Missing PDFs remain visible.

Within a paper, findings still needing review come first. Submitted reviews appear
in a muted section at the bottom, with **Review again** available. The counts show
remaining and submitted drafts; a partial review stays in the remaining section.
After **Send this review** succeeds, the next unreviewed draft from the same paper
opens automatically. When none remain, you return to that paper's list. This tracks
review submission on the current draft version, not scientific approval.

Each draft follows three steps: read the finding and outcome, check the passages
against the PDF, then choose agree, disagree or unsure. A partial review is useful.
Unchecked passages remain open. Study details, limitations and provenance remain
available in an expandable section. Use **Correct the finding or its measurement**
to edit the behaviour and record its assessment/task separately, including the
subtest or score. Proposed measurement edits are version-checked on import and do
not approve the finding. Maintainer controls are under **Maintainer tools** on Home.

The 2026-11-25 target audit is metadata triage of the published drafts. Unclear
composites, clinical endpoints and imaging/method findings require source review;
they are not automatically renamed as behaviours. A named measurement is not a
verification of its version, scoring or scientific interpretation.
The second measurement pass is recorded in
`logs/publication/measurement-verification-2026-11-25.json`: 360 previously
unresolved fields in 30 papers now have source-supported instruments/tasks and
metrics. Each definition links to a cited PDF page; the draft view exposes it under
**Measurement source**. Harmonized meta-analysis anchor scales, study-specific
composites and predictor assessments are distinguished explicitly. The captured
1,395-finding export has 877 unresolved measurement fields after this pass; later
publication batches may add more. No claims, targets or approval states changed.

## Where human decisions enter the process

| Stage | Person's task | What it does not do |
|---|---|---|
| Screening | Decide eligibility from the title/abstract, then the main paper; resolve duplicates | Uploading a PDF does not include it |
| Source preparation | Verify the paper/version and resolve missing or over-50-page sources | Downloading and preparing do not start models |
| Local extraction and model review | Choose when to run `kb.py extract` and `kb.py review`; inspect failures and unresolved evidence | Completing these calls does not approve findings |
| Source verification | Check proposed relationships, personal factors, timing, analysis scope, tables and figures against the PDF; resolve omissions | Agreement between models does not replace this check |
| Draft review and approval | Review mapped KB drafts in the portal; authorized approvers approve under the governance policy | Applying screening records does not approve an extraction |

Relationship review saves a local `review.html` with its
source evidence and unresolved checks. It does **not** automatically create portal
drafts. Mapping source-verified proposals into the KB schema remains a separate
maintainer task. The portal's Drafts page shows mapped drafts, not every completed
model run. Existing published findings keep their recorded provenance until
reviewed replacements are approved.

## Upload a paper for screening

On **PDFs**, use **Upload any paper**. Choose or drop a main PDF, then check its
title and DOI. Metadata is read in the browser; no external model receives the PDF.
The portal checks the complete screening register and pending uploads by DOI,
then normalized title. Ambiguous matches require selection; conflicting DOIs
require correction. An unrecognized title or missing DOI can still need a later
manual duplicate check.

A matching paper keeps its screening decisions and its title/abstract queue position.
An unmatched paper is appended to title/abstract screening as a record
from another source, with its uploaded PDF available to reviewers immediately.
Uploading never includes a paper automatically. PDFs stay in the private upload
bucket; only bibliographic metadata and intake records enter GitHub.

The normal **Apply** operation registers the paper without promoting it to the top
of title/abstract screening. Full-text screening can still prioritise available PDFs.
During Apply, the panel shows a live **Applying N of M** counter, followed by
**Checking changes**, **Publishing changes** and **Rebuilding sites**. The counter
reports records being processed, not approved findings. It comes from the workflow;
fast records may finish between the three-second refreshes. The two site builds
are matched to the exact commit that Apply published. A failed check or rebuild
is shown separately, never as a completed publication.

After successful publication, refresh the portal and continue screening. Screening
decisions need no terminal command. Uploaded PDFs are separate: use `kb.py sync`,
or `kb.py sync --intake --wait` to also prepare them once processing is idle.
Neither starts model extraction or local source review.

The maintainer panel counts only hosted actions in its Apply button. Uploaded PDFs
are listed separately as awaiting local download. Edits whose draft no longer
exists remain preserved in the inbox and are listed as needing attention; repeated
Apply clicks do not resolve them.
PDF retrieval still happens on the maintainer's machine through `portal_import.py`;
CI deliberately skips PDF retrieval. New upload identifiers start with `U` and
remain stable; if a concurrent registration already exists, the importer retains
an alias so earlier PDF links and screening decisions still resolve.


The review portal is where collaborators help check the knowledge base.
You sign in with your email, read a draft next to the paper it came from,
and say whether you agree. You can also sort new papers in or out, and
send us a PDF we don't have. Nothing you do there changes the KB
directly: your decisions come back to the maintainer, who applies them
under your name.

If you have been invited, start with **[For reviewers](#for-reviewers)**
below. If you maintain the KB, the one-time setup is in §2 and the
routine, most of which runs itself, in §3.

![The review portal: what moves where. The maintainer's machine publishes annotated PDFs (by licence), the exports and the screening queue to a private Cloudflare Pages site; reviewers sign in with a one-time code and review, screen and upload there; every decision comes back as a record in logs/portal/inbox/ on GitHub, and uploaded PDFs wait in a private bucket, until the maintainer applies them with portal_import.py.](figures/portal-flow.svg)

*The maintainer's machine on the left, the portal in the middle, the
public explorer on the right. Annotated PDFs go out with
`publish_portal.py --sync`; decisions come back as records; only
`portal_import.py` — run by the apply workflow, or by hand — writes
anything into the KB.*

## For reviewers

**Getting in.** Open https://review.aphasia-kb.app. Someone who is not
signed in sees a welcome page with two choices. **I'd like to become a
reviewer** is a short form (name, email, affiliation, a line about your
background); it goes to the maintainer, who adds your email to the
portal's allow-list (and to the Reviewer team, `portal/reviewers.yaml`)
and writes back. **I'm already an approved reviewer** signs you in: type
your email and enter the code that arrives. No account, no password; the
sign-in lasts a week.

**What you can do**

| Page | What you do there | What happens to it |
|---|---|---|
| **Drafts** | Open a draft beside the annotated PDF (the highlights are its passages). For each finding: agree, disagree (say why) or unsure. For each passage: checked, not sure, or a problem (not in the paper, wrong page, does not support the claim, altered). Fix a field the paper contradicts. Select words in the PDF to add a passage, or to mark something the extractor missed. Give an overall verdict. | Comes back as records; the maintainer applies them to the draft. If you are an approver, your verdict runs `promote.py` under your name. |
| **Title/abstract** | Read a title and abstract, decide include / exclude (with a reason) / unsure. Keys `i` `e` `u`. The queue is the prioritised head of the register, 300 at a time. | Written into the screening register under your name. |
| **Full text** | One paper at a time, its PDF beside the decision (keys: i include · e exclude · u unsure · s skip · ← →). Including needs the PDF: if the portal has none, upload it (drop it on the PDF side) or skip the paper for now; skipped papers wait at the end of the queue. | Same. |
| **Upload a PDF** | On any card or draft whose paper the portal lacks. PDF only, up to 60 MB. | Goes to a private bucket, then to the maintainer's papers folder; never to the public site. |
| **PDFs** | The papers included at title/abstract that nobody has a PDF for yet (with links to find them, and an upload control), every annotated PDF this build holds with its licence, and the uploads waiting for the maintainer. | — |
| **My reviews** | What you sent, and whether it has been applied yet. | — |

Your decisions stay in your browser until you press **Send**; sending
writes them to the repository as one commit (one file per decision) and
the page confirms. What you leave as "not checked" stays open for
another reviewer.

**Correct a quotation.** Open **Edit quoted passage** below a quote, correct the
text and PDF page number against the paper, then **Save correction**. For a
sentence crossing pages, fix each page's fragment separately to retain its page
reference. The corrected quote appears immediately and its old passage check is
cleared; check the corrected version before sending your review. **Undo
correction** restores the original text before submission. Original and corrected
text, page numbers, reviewer and date are retained in the edit audit. The importer
refuses a correction if the original passage has changed since it was opened.
The PDF itself is not rewritten; its existing highlights may need regeneration.
Use **Edit claim or measurement** to change the finding's proposed claim.

**Check shared samples once.** Mark a `supports sample` passage as checked and
matching sample checks are reused across findings and drafts from the same paper
in this browser. A reused check is labelled and its original draft, finding,
passage, reviewer and date are included in the submitted review audit. Your
finding decisions and overall approval are still separate.

Reuse requires identical sample details, recorded subgroup/analysis counts and
timing, plus the same quoted passage, page and section. A changed sample or PDF,
a different reviewer, local finding edits, or a concern prevents reuse. Without
a known PDF version, reuse is limited to the same draft version. Clearing or
questioning a shared sample check withdraws that shared check; explicit concerns
are never overwritten. The cache belongs to the signed-in reviewer in this browser,
so clearing browser storage or using another device requires new checks. Existing
checks made before this feature are not silently attributed to the signed-in user.

The portal is a snapshot: it is rebuilt a few minutes after what
reviewers sent has been applied, which the maintainer does with one
button and which also happens on its own every six hours. Your decisions
reach the repository the moment you send them, but the queues change at
the next build; a paper you included at title/abstract shows up under
**Full text** then, not immediately.

**Who approves.** Everyone on the Reviewer team can review; those marked
`approver: true` can approve, and are the accountable person for what
they approve ([GOVERNANCE.md](GOVERNANCE.md) §2). An approve from anyone
else is kept as an opinion the maintainer reads.

**The papers.** Creative-Commons papers are served openly and linked from
the explorer. Every other annotated PDF is behind the sign-in, for the
Reviewer team only, like a shared folder with a lock. Please don't pass
them on.

## 1. How it is built

Three rules shape the design.

**Nothing enters the KB from the web.** The portal can only append JSON
records to `logs/portal/inbox/`. They are applied by `portal_import.py`
— in GitHub Actions when the maintainer presses **Apply now** (or every
six hours), or by hand — and `promote.py` stays the only way into the
canonical folders. The button starts a workflow; it does not write.

**Reviewers are identified by Cloudflare Access.** Access checks the
email before the portal's code runs; the API checks the signed token
again and stamps every record with that email.

**Licences decide what is public.** Annotated PDFs of papers whose
published version is Creative Commons (`screening/licences.yaml`: `cc`)
are served openly on the `cc/` path and linked from the explorer. A
`cc_manuscript` paper (only the accepted manuscript is openly licensed)
stays behind the sign-in, because the copy in `papers/` may be the
publisher's version, until a person checks that file and runs
`python scripts/publish_portal.py --confirm-public-copy @Key --by <name>`
(open both the source PDF and its annotated copy first): that records
the checksums of both files, and changing either one later, including
re-annotating it, makes it private again. All other annotated PDFs need the sign-in. The open path
serves only the files the current build lists in `public-pdfs.json`, and
public responses are not cached, so a licence correction takes effect at
the next deploy even if removing the object from the bucket failed
(`--sync` keeps retrying such deletions, listed as `pending_deletions` in
`portal/papers.json`, and exits with an error until they succeed).
Source PDFs are not public: `papers/` stays local, except that the PDF
of a paper awaiting full-text screening is uploaded to the private
`pdf/` path so signed-in reviewers can read it.

**The PDFs live in a bucket, not in git and not in the deployment.**

Large knowledge-base exports are packaged only in deployment copies by
`scripts/package_export.py`. Above 20 MiB, the JSON URL contains a
`_kb_json_parts: 1` manifest pointing to content-addressed UTF-8 parts, each at
most 4 MiB. `explorer/load-export.js` reconstructs the exact original text and
checks its byte count and SHA-256 before the explorer or portal uses it. Review
bindings still hash the original export, and the repository's `export/*.json`
files remain ordinary complete JSON for downloads and other consumers. Clients
fetching a deployed JSON URL directly must support the manifest format. The
Pages, public-site and portal builds all apply the same packaging step.
`publish_portal.py --sync`, on the maintainer's machine, mirrors the
annotated PDFs into a private R2 bucket (`cc/`, `pdf/`) and writes
`portal/papers.json`, an index of names, licences and checksums that is
committed. Two small functions serve the files from the bucket. Because
the build only needs the index, GitHub Actions rebuilds and deploys the
portal on every push, exactly as it does the explorer.

Record kinds, and what the import does with them:

| Record | From | Applied as |
|---|---|---|
| `screen` | a screening decision | `screening/candidates.yaml`, `by: <name>` |
| `verdict` | per-finding answers + overall verdict | the draft's `portal_reviews`; `promote.py` when the reviewer is an approver and `--promote` is given |
| `edit` | a changed field, added or corrected passages | the finding, stamped `edits: {by, date, fields, via: portal}`; skipped as stale if the field changed since |
| `mark` | a passage no finding covers | the draft's `reviewer_marks`, for `refocus.py` |
| `resolve` | explicit source-check confirmation and explanation | named reviewer marks set to `done`, retaining the original note and recording the resolving approver, date and inbox record; never approves a finding |
| `comment` | free text | `portal_comments` |
| `pdf` | an uploaded paper | pulled from the bucket into `papers/<Key>.pdf` (or `<Cid>_<name>.pdf`, linked to the candidate), checksum verified, then deleted from the bucket |

Open reviewer notes appear under **Source checks to resolve before approval** on
each draft. A registered approver reads each note and source, explains what they
verified (including pages), and confirms each resolved flag. Once all flags have
a confirmation and explanation, **approved** becomes available. Agree with every
finding, choose the overall decision, then **Send this review**. The resolutions,
any corrections, and the verdict travel together; there is no intermediate
apply/rebuild/reopen step. **Send source checks only** remains available when you
want to submit those checks without a finding decision.

The importer applies resolutions first, then corrections, then the verdict. It
checks approver authority, exact source version, every finding decision and all
remaining flags. Failed corrections or resolutions block approval in that
submission. Resolving flags alone never approves a draft. Previously submitted
resolutions from the same reviewer can be reused against the original version
only through importer-recorded before/after content digests; source changes and
another reviewer's resolutions do not receive that exemption. Original notes,
resolution authors and dates remain in the audit.

**Kept for more review** submits an assessment without approving that draft;
it does not refer to other drafts in the queue.

## 2. One-time setup (maintainer)

1. **Cloudflare account** (free). *Workers & Pages → Create → Pages →
   Direct upload*, project `stroke-aphasia-kb-review` (or change
   `pagesProject` / `portalUrl` in `portal/portal.config.json`).
2. **Zero Trust → Access → Applications → Add → Self-hosted.** Domains
   `review.aphasia-kb.app` and `stroke-aphasia-kb-review.pages.dev`, plus
   `*.stroke-aphasia-kb-review.pages.dev` for preview deployments.
   Policy *Allow*, rule *Emails* = the reviewers (or *Emails ending in*
   `@uq.edu.au` plus named externals). Identity: reviewers sign in with a
   **one-time PIN** sent to their email, so they need no account. A new
   Zero Trust organisation may start with *Sign in with Cloudflare* only,
   which would make every reviewer create a Cloudflare account: add
   *One-time PIN* under *Integrations → Identity providers*, then in this
   application's *Login methods* switch off *Accept all available identity
   providers*, choose *One-time PIN* and leave *Apply instant
   authentication* on (the sign-in then asks for the email straight
   away). Note the **AUD tag** and the **team name**
   (`<team>.cloudflareaccess.com`).
3. **A second Access application** for the same domains with path `cc/*`
   and one *Bypass* policy (*Everyone*): that is what makes the
   Creative-Commons PDFs public.
4. **GitHub token.** Fine-grained, this repository only, *Contents: read
   and write* and *Actions: read and write* (the second is what lets the
   Apply button start the workflow). Live progress reads GitHub Checks, which are
   readable for this public repository; a private deployment also needs *Checks:
   read*. The workflow itself uses its short-lived token with *Checks: write* to
   publish progress, without making extra Git commits. It is the portal's only secret.
5. **Variables.** `ACCESS_TEAM_DOMAIN` (the team name), `ACCESS_AUD`,
   `GITHUB_REPO`, `GITHUB_BRANCH`, `MAINTAINERS` (who may press Apply) in
   `portal/wrangler.toml`; the token as a secret: `npx wrangler pages
   secret put GITHUB_TOKEN --project-name stroke-aphasia-kb-review`.
6. **Reviewer team.** `portal/reviewers.yaml`: each email → `human:<name>`,
   `approver: true/false`, and `maintainer: true` for whoever should see
   the Apply button (the same email goes in `MAINTAINERS`). The Access
   policy decides who may *enter*; this file decides what their verdicts
   *do*.
7. **Tools.** `cd portal && npm install` (pdf.js, wrangler), then
   `npx wrangler login` once.
8. **Buckets.** `npx wrangler r2 bucket create stroke-aphasia-kb-pdfs`
   (the annotated PDFs and the abstracts cache; `publish_portal.py --sync`
   fills it) and, optionally, `npx wrangler r2 bucket create
   stroke-aphasia-kb-uploads` (PDFs reviewers upload; without it the upload
   control is hidden). Both bindings are already in `wrangler.toml`. Both
   buckets are private: the portal's functions read the first, and only
   `portal_import.py` on your machine reads the second.
9. **Domain** (optional). The project answers at
   `<project>.pages.dev` from the start; the public address is a custom
   domain added under *Workers & Pages → the project → Custom domains*
   (`review.aphasia-kb.app`; Cloudflare writes the DNS record when the
   zone is in the same account). The explorer's own domain,
   `aphasia-kb.app`, is GitHub Pages: a `CNAME` file in the Pages
   artifact (written by `.github/workflows/pages.yml`), the domain set
   in the repository's *Settings → Pages* with *Enforce HTTPS*, and in
   the Cloudflare zone four `A` records at the apex pointing at GitHub
   Pages (185.199.108–111.153). They were *DNS only* at first, so GitHub
   could issue its certificate, and are *Proxied* since 10 November 2026
   (with SSL/TLS mode *Full*), because a network filter was cutting
   direct connections to the new domain. With the proxy came three zone
   settings that keep updates immediate: *Browser Cache TTL: Respect
   existing headers*, a cache rule that bypasses Cloudflare's cache for
   the GitHub-hosted names, and a response-header rule that sets
   `Cache-Control: no-cache` on them, so a browser asks for a new
   version at every visit. Both addresses live in
   `portal/portal.config.json`; the export and the portal build read
   them from there.

10. **Let CI build and deploy.** In Cloudflare, *My profile → API tokens →
    Create*: *Cloudflare Pages: Edit* and *Workers R2 Storage: Edit* on
    this account. In the repository, *Settings → Secrets and variables →
    Actions*: `CLOUDFLARE_API_TOKEN` (that token),
    `CLOUDFLARE_ACCOUNT_ID`, and `PORTAL_PUSH_TOKEN`: a second
    fine-grained GitHub token (this repository, *Contents: read and
    write*) that the apply workflow pushes with, because `main` is a
    protected branch that only the maintainer's own token may bypass. A
    push made with it also starts the builds, so both sites refresh after
    an apply. From then on every push to `main` runs
    `.github/workflows/portal.yml`, which fetches the abstracts cache from
    the bucket, assembles the portal and deploys it; and
    `portal-apply.yml` applies the inbox when asked (the button) or every
    six hours. `publish_portal.py --deploy` from your machine still works
    and is the fallback.

11. **The welcome page.** Everything on the portal is behind the sign-in
    except `/welcome/`. Two settings make that so:
    - *Zero Trust → Access → Applications*: a third application for
      `review.aphasia-kb.app` with path `welcome` and one *Bypass* policy
      (*Everyone*). Only that path: never `pdf/`, `api/` or the site root.
    - *Rules → Redirect Rules* on the zone: when the host is
      `review.aphasia-kb.app`, the path is `/` and there is no
      `CF_Authorization` cookie, redirect (302) to
      `https://review.aphasia-kb.app/welcome/`. Cloudflare applies
      redirect rules before Access, so a visitor without a session sees
      the welcome page and a signed-in reviewer goes straight in.

    The page's **Sign in** button points at `/api/signin`, which is behind
    Access like the rest of `/api/`: Cloudflare asks for the email and the
    code, then the reviewer lands on the portal. Its form posts to
    `/welcome/request`, the portal's only public endpoint. A request is
    kept in the private uploads bucket under `requests/` (never in this
    repository, which is public) and shown to maintainers on the portal's
    Home, under **Reviewer requests**.

12. **Reviewer requests by email** (optional). Without it, a new request
    starts `.github/workflows/portal-request.yml`, which opens an issue
    saying one is waiting (no name, no email), and GitHub notifies you.
    To get the request itself in your inbox instead:
    - *Email → Email Routing* on the zone: **Onboard domain** (Cloudflare
      adds the mail records), then **Destination addresses**: add each
      address in `MAINTAINERS` and click the link Cloudflare sends to it.
    - `cd portal/mailer && npx wrangler deploy` once: a small Worker with
      no public address that sends through Email Routing, only to those
      verified addresses, from `review-portal@aphasia-kb.app`.
    - In `portal/wrangler.toml`, uncomment the `[[services]]` block that
      binds it as `MAILER`, commit and push.

    Email Routing writes only to your own verified addresses, so the
    portal cannot write to the person who asked: the **Write to them**
    button beside a request opens a ready-written welcome in your own
    mail program.
### Trying it on your own computer first

```bash
python scripts/publish_portal.py
python scripts/portal_dev.py --by you@uq.edu.au
python scripts/portal_import.py
```

`portal_dev.py` serves the built portal at http://127.0.0.1:8768/ as the
email you pass, standing in for Access, the GitHub write and the buckets:
PDFs come straight from `papers/`, records go to `logs/portal/inbox/`
under the same names, uploads to `portal/.uploads/`. Apply them with
`--execute` or delete them after a trial. `cd portal && npm test` covers
the Access token check, the batched write, the upload, the PDF routes and
the Apply endpoint with fakes.

## 3. The routine

Most of it runs itself. A reviewer presses **Send**; the records land in
`logs/portal/inbox/` as one commit. You press **Apply now** on the
portal's Home (it appears for the emails in `MAINTAINERS`), or wait: the
apply workflow also runs every six hours when the inbox is not empty. It
applies the records with `portal_import.py --execute --promote
--skip-pdf`, commits under `portal-apply`, pushes, and starts the explorer
and portal builds, so a few minutes later both sites show the new state
and reviewers see "applied" under **My reviews**. Nothing on your machine
is involved.

The sites are built once per apply, not once per decision. What a
reviewer sends, and each PDF they upload, is a small file committed to
`logs/portal/inbox/`; a push that only adds such files starts no build
and no test (`paths-ignore` in `pages.yml`, `portal.yml` and `test.yml`),
because nothing on either site changes until the records are applied.
The portal itself shows what has been sent and uploaded straight away;
it asks GitHub and the bucket, not the build. The "Papers ready to
extract" notice follows the same idea: it reacts to an apply or to your
own push, and looks for newly uploaded PDFs four times a day instead of
after each upload.

**Extraction** is the one step the portal cannot do: it runs the local
model on the PDFs in OneDrive. Everything up to it is online: full-text
screening and PDF uploads in the portal, citation keys in the apply
workflow (`screen.py register`). When included papers wait for
extraction, the `extract-notice` workflow opens the issue *Papers ready
to extract*, assigned to you, so GitHub emails it, with the list and one
command to paste into Terminal:

```bash
cd ~/GITHUB/stroke-aphasia-kb && git pull && python scripts/extract_ready.py --execute
```

It takes the PDFs uploaded in the portal into papers/, registers keys and
renames PDFs, extracts each paper that has its PDF (20–30 min each), syncs
the annotated PDFs and the PDFs of papers awaiting full-text screening
(served privately as `pdf/<id>_fulltext.pdf`, so the full-text screen can
show them; `publish_portal.py --sync` alone does just this part), commits only what it wrote and pushes. The drafts then
show in the portal's Drafts queue and the issue closes itself once nothing
is left (it is commented on, so emailed again, whenever the list changes).
`python scripts/extract_ready.py` alone lists what is waiting. Make sure
GitHub sends you email for issues assigned to you (Settings →
Notifications).

Otherwise, two things still happen here, because they need the papers folder:

```bash
python scripts/publish_portal.py --sync
git add portal/papers.json && git commit -m "Annotated PDFs synced" && git push
```

after extracting or re-annotating (`--dry-run` first if you like): it
uploads only the PDFs whose checksum changed, moves a PDF between `cc/`
and `pdf/` when its licence category changed, deletes what is gone, and
refreshes the abstracts cache in the bucket. And, when reviewers have
uploaded PDFs (the apply workflow leaves `pdf` records in the inbox):

```bash
git pull
python scripts/portal_import.py --execute --kind pdf
python scripts/intake_papers.py --execute
python scripts/refocus.py --all --execute
git add -A && git commit -m "Uploaded PDFs taken in" && git push
```

`refocus.py` is for the passage marks reviewers sent, which need the
local model; skip it when there were none. A dry run (`portal_import.py`
without `--execute`) lists any email not yet in the Reviewer team.

**When someone asks to become a reviewer** you are told (by email or by
GitHub, see step 12) and the request is on the portal's Home under
**Reviewer requests**. To accept: **Add in Cloudflare** copies the email
and opens the edit page of the *Reviewers* policy (the address is
`accessPolicyUrl` in `portal/portal.config.json`): paste the email into
the *Emails* box and save. Then add a block for the person in
`portal/reviewers.yaml` and push, **Write to them**, and **Remove from
list**. Removing only clears the request; it does not write to anyone.

## 4. Files

```
portal/web/                    the portal page: index.html, app.js, portal.css (the explorer's stylesheet is reused)
portal/web/welcome/            the public welcome page: sign in, or ask to become a reviewer
portal/functions/              Pages Functions: _middleware.js (Access check on api/ and pdf/), api/me.js, api/reviews.js,
                               api/upload.js, api/apply.js (the button), cc/ and pdf/ (PDFs from the bucket),
                               welcome/request.js (the public form), api/signin.js, api/requests.js (the maintainer's list)
portal/lib/requests.js         reviewer requests: checking, keeping them in the bucket, telling the maintainer
portal/mailer/                 the optional mail Worker (Email Routing), deployed by hand: npx wrangler deploy
portal/lib/github.js           the GitHub writes (one record, or a batch as one commit), shared by the functions
portal/lib/pdfs.js             serving a PDF from the bucket
portal/functions/test/         node --test: token check (generated key pair), reviews, upload, pdfs, apply, requests (fakes)
portal/papers.json             the index of the annotated PDFs in the bucket (written by --sync, committed)
portal/portal.config.json      project name, bucket name, portal URL, explorer URL
portal/reviewers.yaml          the Reviewer team: email → human:<name>, approver yes/no, maintainer yes/no
portal/wrangler.toml           Pages project settings, non-secret variables, the two R2 bindings
.github/workflows/portal.yml   build + deploy on every push; portal-apply.yml: apply the inbox (button, or every 6 h);
                               portal-request.yml: flag a waiting reviewer request as an issue
portal/package.json            pdfjs-dist (vendored into dist/ at build) and wrangler
portal/dist/, portal/.uploads/ built site and local uploads — git-ignored
scripts/publish_portal.py      --sync the PDFs to the bucket; assemble dist/; deploy
scripts/portal_dev.py          serve dist/ locally
scripts/portal_import.py       apply the records
logs/portal/inbox/, applied/   records waiting; records applied (the audit trail)
tests/test_portal.py           the Python side
```

## 5. Limits and choices

One commit per **Send**: every record is its own file in the inbox,
fully attributed, but a send of forty screening decisions is one commit
(the git data API builds one tree), so the explorer's Pages workflow
rebuilds once per send rather than forty times. The import does not
care how the files arrived.

The portal is a snapshot of the build; "My reviews" and the maintainer's
inbox count are live. The apply workflow redeploys after applying.

Access free tier: 50 users; Microsoft or Google sign-in can be added to
the Zero Trust team. Preview deployments (`--branch` other than `main`)
get their own URL under the same Access rules.

Copyright: the private site is a shared folder with a lock for named
collaborators. Do not add a Bypass policy to `pdf/`. Uploaded PDFs travel
the other way on the same footing and never reach the public path; their
licence decides that at the next build like every other paper. One upload
per paper; the uploader may replace it, nobody else can until the
maintainer has pulled it.

## Dysphagia review

[review.dysphagia-kb.app](https://review.dysphagia-kb.app/) uses the same interface,
styles, navigation and PDF viewer as Aphasia: Home, Drafts, Title/abstract,
Full text, PDFs and My reviews. Its sign-in audience, D1 decisions and private R2
bucket remain separate. It never loads the Aphasia findings export.

- **Title/abstract:** papers mentioning FEES, endoscopic swallowing evaluation,
  VFSS, videofluoroscopy or modified barium swallow in their title/abstract appear
  first. Original order is retained within each group; no record is removed and
  priority is not an eligibility judgement. One paper is shown at a time.
- **Include** advances to the next paper. Previous revisits the choice. Decisions
  stay in this browser until **Send decisions** is pressed. Exclude stays on the
  paper so you can supply a reason. The last paper stays visible with an end notice.
- **Full text:** saved title/abstract includes appear immediately. Read the PDF
  beside the decision. Full-text inclusion requires a collected or uploaded PDF;
  otherwise upload it or skip for now. Stage decisions have separate revisions and
  append-only audits, so full-text assessment never overwrites title/abstract work.
- **PDFs:** collected copies can be opened, missing papers can be uploaded against
  their screening records, and existing uploads are preserved. Uploads stay under
  `uploads/` in `dysphagia-kb-private`; this page does not add new candidate records.
  The open-access local sync remains separate from reviewer-upload handling.
- **Save work:** backs up unfinished findings and passage edits in private storage,
  using the same conflict-protected service as Aphasia. Existing unprefixed Dysphagia
  source digests remain valid; changing a digest never inherits approval.
- **Submit review:** records the version-bound assessment and a durable delivery job
  together, then sends it to the shared GitHub inbox. If GitHub is unavailable the
  saved job retries every 15 minutes. Retrying after a lost response cannot create a
  second record. Delivery pending is distinct from submitted and published.
- **Approve and submit:** only the registered approver can do this. The GitHub importer
  re-runs the same validation as the portal against `chapters/dysphagia/packets/`.
  A passing approval creates canonical evidence under `chapters/dysphagia/approved/`;
  the site rebuilds and the matching draft leaves the active queue. A changed source,
  unresolved check or structural clinical hold prevents publication.
- **My reviews:** shows saved decisions, delivery/publication receipts and reasons a
  submission needs attention. Screening decisions can be exported as CSV.
- **Drafts:** completed extraction packets enter the shared source reviewer.
  A candidate's exposure/outcome label is not a result statement. The reviewer
  shows it separately and requires a source-supported claim before approval.
  Full-text inclusion alone does not create or approve findings.

For each result, verify the population, one measured outcome, actual comparison,
direction or null result, assessment timing and material qualifications. Record
magnitude and uncertainty where reported; explicitly preserve missing information.
Separate PAS, residue, secretions, oral intake and physiological timing unless the
paper explicitly analyses a composite. Separate bolus conditions and analyses.
An uncontrolled before/after change is not a sham-controlled effect. A review's
synthesis and its cited primary studies are different evidence and cannot be
counted independently as replications.

Label-only claims cannot be approved by checking passages and resolving notes.
The browser and server both enforce this, including older uploaded packets.
Cited-study results, bundled outcomes and methodological endpoints remain held
for corrected extraction; an edited sentence alone cannot clear those structural
problems. “Kept for more review” and “rejected” remain available. Saved reviews,
source versions and original proposals are preserved.

The repeatable audit is read-only and starts no models:

```bash
python scripts/dysphagia_quality.py /path/to/dysphagia-batch --out /path/outside/repository/audit.json
```

This checks candidate structure and source links; it does not establish clinical
correctness or complete paper coverage. New model-generated result sentences also
remain unapproved until checked against their cited Methods and Results.

The old production title/abstract browser backup is copied once into the new
reviewer's local state, preserving notes and reasons; the original backup remains.
Saved decisions are read from the existing tables, without reimporting or resetting
records. The full-text tables are provisioned additively before first deployment; routine
website publishing does not require database administration permission. For a fresh
installation, run `wrangler d1 execute dysphagia-screening-staging --remote --file
staging/dysphagia/schema.sql --config deployment/dysphagia-review/wrangler.toml`
using an authorised setup session before deploying the Worker. Also apply
`deployment/dysphagia-review/draft-reviews.sql` once to provision versioned finding
assessments and the durable submission outbox; all statements are additive.
The shared frontend fixes mouse-click Include advancement in Aphasia as well.

The candidate audit also identifies missing endpoints, separately described
comparisons combined into one record, and result-attribution disagreements where
both independent extraction passes classified the evidence as context rather than
a current result. These are correction holds, not evidence exclusions; the original
passages and model attempts remain available. Resolve them in a corrected candidate
version, then review that version. A source-note checkbox alone does not split a
combined result or turn background prose into a study finding.

### Dysphagia annotated sources

Private review packets name `annotated_pdf` and use it as the default `pdf`, retaining
`original_pdf` and the original source SHA-256. The shared viewer opens the annotated copy and
reports unlocated passages. Source PDFs are never edited. Annotation caches retain
placed/missed passage reports and use a content hash of the source, passages and
annotation code. Highlights locate selected evidence; they do not verify a claim
or establish extraction completeness.

For already reviewed packets, use `scripts/sync_dysphagia_annotations.py BATCH`
with the existing Cloudflare authentication. It reads the live packet, publishes
an annotated copy and updates only its PDF metadata, preserving finding content
and review bindings. The normal review-aid publisher also generates annotated
copies for new packets. Do not regenerate scientific findings just to add highlights.

Both supported publishers acquire the same D1 `review_publication_lock` before
reading or changing live publication metadata. This serializes publication across
machines; browser review saves use separate storage and remain available. The lock
does not expire automatically: if a publisher is killed, confirm it has stopped
before clearing its `review-aids` lock row. Do not write packets or the index with
ad hoc upload commands that bypass this lock. The annotation-only publisher does
not rewrite the paper index. The normal publisher refuses to overwrite a packet
whose source, findings or review bindings differ; use a new versioned batch for
new scientific evidence. Cached annotations are staged from a source snapshot and
checked for unchanged page count and text before being committed to the cache.


### Keeping review work together

- **Save work** stores the full unfinished review in the private Cloudflare workspace. It is not an approval or a GitHub submission.
- **Submit review** writes the assessment to GitHub. New inbox commits automatically start the application workflow; source checks, version checks and approver permissions still apply. The sites rebuild after successful application.
- **My reviews → Download all browser review work** creates a recovery copy of this browser’s reviews, earlier draft versions and your shared passage checks. It does not submit or approve anything. Keep this file when moving browsers or reconciling older work.

A source review by an agent is recorded separately from human decisions. If a scientific finding changes, the earlier decision remains in history and does not approve the new wording. Conflicting browser edits should be preserved in a backup before reconciliation, not silently overwritten.

### Focused review queues

The existing draft filter includes **Ready to confirm** (no remaining classified
blockers) and **One thing to check** (one human source-check obligation). These are
review aids, not approval decisions. Both require completed checks against the
current draft and source PDF. Missing PDFs, unfinished preparation, stale model
reports and interrupted model reviews stay outside these filters; structural
problems and multiple human obligations remain in the full queue.

For a focused finding, open **Show in paper**, verify the concern, and record what
you checked, including pages and any caveats. Confirm the acknowledgement before
requesting approval. The importer and promotion boundary recompute the blocker;
a stale or mismatched acknowledgement cannot approve it. Existing per-finding,
source-passage and reviewer-mark checks still apply. If resolving a mark changes
the remaining obligations, reload the current draft before submitting a new
focused acknowledgement. Local and hosted portals accept the same resolution
and acknowledgement records.

Agent source repairs and model opinions do not count as human scientific
approval. The agent-source-repair hold cannot be cleared by machine preparation.
Approved findings retain the focused acknowledgement and resolved source-check
notes in their review provenance. This feature does not resume automatic approval
or apply saved repair proposals to drafts.

The focused acknowledgement applies to the focused route. General human review
of a draft with multiple obligations retains its existing approval rules; the
focused filters do not grant or remove scientific authority. A valid extra
acknowledgement is retained as a note when the same submission has already
resolved the last blocker. Importer metadata writes record byte hashes and
content digests in `logs/portal/source_lineage/`: comments, opinions and mark
resolutions preserve matching model-review history, while scientific edits break
that chain and require a fresh source review.
