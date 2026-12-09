# 📈 EarningsPulse

**Sentiment & health from every quarterly result.**

[![tests](https://github.com/zabriskieone/earnings-sentiment/actions/workflows/tests.yml/badge.svg)](https://github.com/zabriskieone/earnings-sentiment/actions/workflows/tests.yml)

EarningsPulse is a free Mac app (plus a browser version for Linux and Windows) that reads
every quarterly result a company files with the US SEC and shows:

* **Management tone**: is the language in the MD&A and the earnings press release
  getting more positive or more cautious? Scored with the Loughran-McDonald finance
  dictionary and an AI model of your choice (FinBERT, FinBERT-tone or DistilRoBERTa),
  all running on your own computer.
* **Financial trends**: revenue, EPS, margins, cash flow and balance sheet, each
  compared with the **previous quarter** and the **same quarter last year**.
* **Financial health**: a transparent 0–100 scorecard plus the Piotroski F-Score.
* **What changed**: a plain-English summary of the latest quarter with an overall
  *Improving / Stable / Deteriorating* call.
* **What changed in the words** *(new in 0.4)*: every sentence of the MD&A and risk
  factors matched against the same quarter last year (or last quarter): new,
  reworded and dropped sentences, with cautionary language flagged.
* **Portfolio and alerts** *(new in 0.4)*: follow your companies in one sortable
  table (health, tone, growth, margins), paste a list of tickers to add them all,
  and get a Mac notification when one files new results; new 10-Q/10-K reports are
  analysed automatically while the app is open.
* **Compare companies** *(new in 0.4)*: two or three side by side, lined up by
  calendar quarter so different fiscal years compare fairly.
* **Downloadable report** in HTML (interactive charts, works offline) or PDF,
  plus CSV/JSON data.
* **New look** *(new in 0.7)*: the Harbor palette (navy and teal) in light and dark, cleaner charts
  whose values appear in each card's header as you hover, search and the companies you watch at
  the top of the sidebar, Settings in sections, and a Frosted or Liquid glass finish.
* **More models, and your own** *(new in 0.7)*: two more finance models (DeBERTa), plus
  **Add your own**: a model from Hugging Face, a folder or a link is checked, timed and compared
  with your current model before you use it.
* **Red flags** *(0.6)*: three published screens in the Health tab, the Overview
  and the Portfolio table: earnings manipulation (Beneish M-Score), financial distress
  (Altman Z″, no share price needed) and earnings quality (accruals), each showing
  what drives it. Not applied to banks and insurers.
* **AI summaries** *(0.9, optional)*: a short plain-English brief at the top of every
  company, a summary of what changed in its text, and a weekly brief on Today. Written
  free and privately on your Mac by **Apple Intelligence** (macOS 26) or an **open model**
  (Microsoft Phi-4-mini, downloaded once), or by **Claude** with your own Anthropic key.
  The AI only sees numbers EarningsPulse already worked out plus a few filing sentences,
  and **every number it writes is checked** against them before you see it
  ([how](docs/METHODOLOGY.md#10-ai-summaries-since-09)).
* **Confirmed earnings dates** *(0.8.3, optional)*: there's no official earnings calendar,
  so dates are estimated from each company's own calendar a year earlier. Paste a free
  [Alpha Vantage](https://www.alphavantage.co/support/#api-key) key in Settings → Data
  sources and the app downloads every scheduled US earnings date once a day and marks them
  **confirmed**. The key stays on your Mac (not in backups or diagnostics).
* **What's new** *(0.8.1)*: after each update the app shows a short page of highlights
  with pictures and a **Show me** button for each; the update banner previews the next
  version's highlights before you download; Settings → Updates lists every version.
* **Today** *(0.8)*: the app now opens on a plain-English summary of the companies you
  follow ("Two of your four companies are improving"), one sentence on the latest result,
  who is expected to report next, and their latest announcements.
* **Discover** *(0.8)*: rankings across every company that files with the SEC (fastest
  revenue growth, biggest margin gains, profit growth), who is expected to report this
  week, and what was just filed, straight from the SEC's own data.
* **Company news** *(0.8)*: a News tab on every company with its 8-K announcements
  (results, leadership changes, deals, debt, restatements) in plain English, each press
  release's headline and its tone.
* **Alerts inbox** *(0.8)*: results, new reports, new red flags and company news in one
  place, with a choice of which ones also pop up as Mac notifications.
* **Welcome** *(0.8)*: first launch asks for your SEC identity and a few companies to
  follow, then analyses them in the background.
* **Insider trades** *(0.6)*: what directors and officers bought and sold in the
  last 12 months (SEC Form 4). Open-market purchases come first; planned 10b5-1 sales
  are marked; grants and tax withholding are only counted.
* **Early tone** *(0.6)*: when a Portfolio company releases results, its press
  release is scored straight away and the alert says whether tone rose or fell vs the
  previous release, days or weeks before the 10-Q arrives.
* **Ready to share** *(0.5)*: a short tour on first launch, a notice when a new
  version is out, one-click **backup and restore** of your portfolio and settings, and
  **Copy diagnostics** (with your name and e-mail removed) for when something needs fixing.
* **Keyboard and accessibility** *(0.5)*: press **⌘K** to jump to any company or
  screen, **⌘1–5** for Today, Discover, Analyze, Portfolio and Alerts, **⌘+ / ⌘−** or Settings → Text size for larger text,
  visible keyboard focus, and labels for VoiceOver.

Search **any company that files 10-Q/10-K reports with the SEC**, then press
*Analyse*. Every figure links back to the filing it came from.

![EarningsPulse Today screen](docs/images/app-today-light.png)

> **Disclaimer**: a hobby research tool. Automated text and ratio analysis of
> public filings is not investment advice. Verify figures against the linked
> filings.

---

## Install the Mac app

Open **Terminal** and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/zabriskieone/earnings-sentiment/main/install-app.sh | bash
```

It downloads the latest release for your Mac (Apple silicon or Intel), puts **EarningsPulse** in your
Applications folder and opens it. Run the same line again to update; add `--uninstall` after `bash -s --`
to remove it.

Prefer a download? Get the `.dmg` from the [latest release](https://github.com/zabriskieone/earnings-sentiment/releases/latest)
(**arm64** = Apple silicon, **x64** = Intel), open it and drag the app to Applications. Since 0.4.1 the app is signed
with a Developer ID and notarised by Apple, so it opens with a double-click like any other Mac app.

**First launch:** enter your name and e-mail (the SEC requires it), then open **Models** to download an AI tone model:

![Models screen](docs/images/app-models.png)

| Model | Download | Best for |
|---|---|---|
| [FinBERT](https://huggingface.co/ProsusAI/finbert) | 406 MB | A reliable default for MD&A and press releases |
| [FinBERT-tone](https://huggingface.co/yiyanghkust/finbert-tone) | 408 MB | The formal language of 10-Q and 10-K reports |
| [DistilRoBERTa Fast](https://huggingface.co/mrm8488/distilroberta-finetuned-financial-news-sentiment-analysis) | 306 MB | Quick scans and Intel Macs (about 2x faster) |
| [DeBERTa-v3 Finance](https://huggingface.co/mrm8488/deberta-v3-ft-financial-news-sentiment-analysis) | 419 MB | A second opinion from a modern architecture |
| [DeBERTa Finance (4 datasets)](https://huggingface.co/RashidNLP/Finance-Sentiment-Classification) | 645 MB | Mixed sources: news, social posts, auditor text |

**Add your own model** (Models → Add your own): give a Hugging Face model name, a folder with `model.onnx`,
`tokenizer.json` and `config.json`, or a link to a `.zip` of them. EarningsPulse checks that the labels are
positive / negative / neutral, runs it, measures its speed and shows how often it agrees with your current
model on sample sentences before you use it. Hugging Face models that only publish PyTorch weights need
converting first (`optimum-cli export onnx --model owner/model out/`); the app explains this.

The models are converted to ONNX by [`tools/export_models.py`](tools/export_models.py) and checked to give exactly the same
results as the originals; they run on your Mac's CPU with no data sent anywhere.

## Browser version (Mac, Linux, Windows)

### Mac or Linux: one command

Open **Terminal** and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/zabriskieone/earnings-sentiment/main/install.sh | bash
```

That's it. It downloads EarningsPulse to `~/EarningsPulse`, sets everything up, asks two quick questions
(include the FinBERT AI model? your name and e-mail for the SEC) and opens the dashboard at
<http://localhost:8501>. The first run takes a few minutes; after that it starts in seconds.

**Next time:** double-click **`Start EarningsPulse.command`** in the `EarningsPulse` folder (first time:
right-click it, choose *Open*, then *Open* again so macOS allows it), or run `~/EarningsPulse/start.sh`.
Running the one-liner again also updates the app to the latest version.

### Windows: one command

Open **PowerShell** and paste:

```powershell
irm https://raw.githubusercontent.com/zabriskieone/earnings-sentiment/main/install.ps1 | iex
```

Needs Python 3.10+ from [python.org](https://www.python.org/downloads/windows/) (tick *Add python.exe to PATH*).
Next time, double-click **`start.bat`** in `%USERPROFILE%\EarningsPulse`.

> Prefer to look before you run? Both installers are short and readable:
> [`install.sh`](install.sh), [`install.ps1`](install.ps1), [`start.sh`](start.sh), [`start.bat`](start.bat).
> Or download the repo (green **Code → Download ZIP**) and double-click the start file yourself.

**What the installer does**
- uses your Python 3.10+, or offers to install one automatically with [uv](https://docs.astral.sh/uv/) if you have none (Mac/Linux);
- keeps everything inside the app folder (`.venv`), so nothing else on your computer changes;
- saves your SEC name and e-mail in `.env` on your computer only (never uploaded);
- only reinstalls packages when an update changes them.

To remove EarningsPulse, delete the `EarningsPulse` folder.

### Docker (alternative)

```bash
git clone https://github.com/zabriskieone/earnings-sentiment.git && cd earnings-sentiment && docker compose up --build
```

Then open <http://localhost:8501>. For a smaller image without FinBERT:
`docker compose build --build-arg WITH_FINBERT=false`.

### Manual setup (developers)

```bash
python -m venv .venv && source .venv/bin/activate
```
```bash
pip install -r requirements.txt -r requirements-finbert.txt
```
```bash
streamlit run app.py
```

### New to earnings reports?

Open the **Guide** tab in the app for a plain-English primer and glossary, or click **How to read this chart**
under any chart.

---

## How long does an analysis take?

| | First run | Repeat run |
|---|---|---|
| Dictionary only, 8 quarters | ~20–40 s (downloads ~30 filings from SEC) | ~2 s (disk cache) |
| With FinBERT, 8 quarters | + ~30–60 s on a laptop CPU (+ one-time model download) | ~2 s |

SEC downloads and sentiment scores are cached in `data/cache/`, so only new
filings are fetched after each results day.

---

## Tracking your portfolio over time (git workflow)

After a company reports, save a dated snapshot and commit it (run these from the app folder; `.venv/bin/python`
is the environment the installer created, or use `python` if you set things up manually):

```bash
.venv/bin/python -m earnings_sentiment snapshot AAPL
```
```bash
git add snapshots && git commit -m "AAPL FY2026 Q4 results snapshot"
```

This writes:

```
snapshots/AAPL/
├── history.csv                # one row per quarter: revenue, margins, tone, health, verdict
└── FY2026-Q4/
    ├── summary.json           # every score + links to the source filings
    ├── report.html            # the full report
    └── report.pdf
```

Several tickers at once: `.venv/bin/python -m earnings_sentiment snapshot AAPL MSFT NVDA`.
Over time, `git log -p snapshots/AAPL/history.csv` shows exactly how each quarter
was read when it came out.

---

## What's inside

**Today** opens first: how the companies you follow are doing, the latest result in one
sentence, who reports next and what they've announced.

![Today, dark mode](docs/images/app-today-dark.png)

**Discover** ranks every company that files with the SEC by revenue growth, gross-margin
change or profit growth, and shows who is expected to report this week and what was just filed.

![Discover](docs/images/app-discover.png)

**Alerts** collects results, new reports, new red flags and company announcements:

![Alerts inbox](docs/images/app-alerts.png)

Pick a company, how many quarters and a tone model for the full deep dive:

![Analyze screen](docs/images/app-analyze-light.png)

**In brief** *(AI, optional)*: the quarter in a headline and five points. Every number is checked against the filing before it's shown, and each point names its source.

![AI In brief](docs/images/app-ai-brief.png)

Every dashboard has the tabs below. Light and dark mode follow your Mac, or switch with the button at the bottom of the sidebar.

![Health tab in light mode](docs/images/app-health-light.png)

| Tab | Shows |
|---|---|
| **Overview** | KPIs with YoY change, "what changed" bullets, revenue and tone charts |
| **Financials** | Revenue/net income, YoY growth, margins, cash flow and buybacks, net cash vs debt, quarterly table |
| **Sentiment** | Tone index, tone by document and method, LM word categories, risk-factor length, and the **evidence sentences** behind each score |
| **Changes** *(Mac app)* | New, reworded and dropped sentences in the MD&A or risk factors vs a year ago or last quarter, with word-level highlights |
| **Health** | Pillar scores, health trend, Piotroski F-Score with every signal, red flags (Beneish, Altman Z″, accruals) |
| **Insiders** *(Mac app)* | Insider purchases and sales from Form 4, last 12 months, purchases first |
| **News** *(Mac app)* | The company's 8-K announcements in plain English, press-release headlines and tone, and when it's expected to report next |
| **Guide** | A primer for beginners, every chart explained, and a searchable glossary |
| **Sources & method** | Links to every filing used and a method summary |

**Changes**: what management added, reworded or dropped since the same quarter last year.

![Changes tab](docs/images/app-changes.png)

With AI summaries on, the Changes tab opens with the two or three things management now says differently, each with the real sentences from the filing:

![AI What changed](docs/images/app-ai-changes.png)

Choose who writes the summaries in Settings → AI summaries: Apple Intelligence (free, private), an open model on your Mac (free, about 2.5 GB), or Claude with your own key (best writing, a few cents a summary).

![AI settings](docs/images/app-ai-settings.png)

On Today, **Your week in brief** sums up all the companies you follow in a few sentences:

![AI week in brief](docs/images/app-ai-week.png)

**Red flags** (Health tab): each screen shows its value against the published cut-off, what drives it, and the last four quarters.

![Red flags](docs/images/app-redflags.png)

**Insiders**: open-market purchases first, then sales (planned 10b5-1 sales marked), and a summary by person.

![Insider trades](docs/images/app-insiders.png)

**News**: every 8-K announcement of the last year, titled in plain English from the items the company declared.

![Company news](docs/images/app-news.png)

**Portfolio** lists every company you follow with its latest verdict, health, tone, revenue
growth, margins, F-Score and red flags.

![Portfolio](docs/images/app-portfolio.png)

Tick two or three rows to **Compare** them, lined up by calendar quarter:

![Compare companies](docs/images/app-compare.png)

![Compare charts](docs/images/app-compare-charts.png)

On first launch a **Welcome** screen asks for your SEC identity and a few companies to follow:

![Welcome](docs/images/app-welcome.png)

A short **tour** introduces each screen (replay it any time from Settings or ⌘K):

![First-run tour](docs/images/app-tour.png)

Press **⌘K** from anywhere to open a company or jump to a screen or setting:

![Command palette](docs/images/app-palette.png)

**Data sources (all free and official)**

* SEC EDGAR APIs — <https://www.sec.gov/search-filings/edgar-application-programming-interfaces>
* 10-Q / 10-K: MD&A and Risk Factors sections
* 8-K Item 2.02, Exhibit 99.1: earnings press release
* Company logos: Financial Modeling Prep public image URL, by ticker (`financialmodelingprep.com/image-stock/<TICKER>.png`). Only the ticker is sent, logos are cached locally, and a monogram tile is shown when none exists

**Methods** (full details and formulas in [docs/METHODOLOGY.md](docs/METHODOLOGY.md))

* Loughran & McDonald (2011), *Journal of Finance* 66(1) — finance sentiment word lists. <https://doi.org/10.1111/j.1540-6261.2010.01625.x>
* Araci (2019), *FinBERT* — <https://arxiv.org/abs/1908.10063>, model [`ProsusAI/finbert`](https://huggingface.co/ProsusAI/finbert)
* Piotroski (2000), *Journal of Accounting Research* 38 — F-Score. <https://doi.org/10.2307/2672906>
* Beneish (1999), *Financial Analysts Journal* 55(5) — M-Score. <https://doi.org/10.2469/faj.v55.n5.2296>
* Altman (1968), *Journal of Finance* 23(4) — Z-Score (Z″ book-value variant used). <https://doi.org/10.1111/j.1540-6261.1968.tb00843.x>
* Sloan (1996), *The Accounting Review* 71(3) — accruals and earnings quality.
* Lakonishok & Lee (2001), *Review of Financial Studies* 14(1) — insider trades. <https://doi.org/10.1093/rfs/14.1.79>
* Li (2010), *Journal of Accounting Research* 48(5) — MD&A tone predicts future performance. <https://doi.org/10.1111/j.1475-679X.2010.00382.x>
* Cohen, Malloy & Nguyen (2020), *Lazy Prices*, *Journal of Finance* 75(3) — changes in 10-K/10-Q wording predict future returns (basis of the Changes tab). <https://doi.org/10.1111/jofi.12885>

---

## Project layout

```
install-app.sh                 one-line installer for the Mac app
desktop/                       Mac app: Tauri shell (src-tauri/) + React interface (src/)
packaging/engine.spec          PyInstaller recipe that bundles the Python engine into the app
tools/export_models.py         builds the ONNX sentiment models published on GitHub Releases
tools/release_notes.py         turns a version's What's new file into its GitHub release page
tools/whatsnew_thumbs.py       small offline screenshots for the in-app What's new sheet
packaging/apple-ai/            Swift helper that talks to Apple Intelligence (built with Xcode 26)
install.sh / install.ps1       one-line installers for the browser version (Mac/Linux, Windows)
start.sh / start.bat           launchers (also "Start EarningsPulse.command" for macOS Finder)
app.py                         Streamlit dashboard
src/earnings_sentiment/
  edgar.py                     SEC client (rate-limited, disk-cached)
  periods.py                   fiscal-quarter mapping (52/53-week years)
  financials.py                XBRL facts -> quarterly table (Q4 derivation, TTM, YoY)
  textextract.py               MD&A / risk-factor / press-release extraction
  sentiment.py                 Loughran-McDonald + FinBERT scoring
  health.py                    scorecard + Piotroski F-Score
  analysis.py                  orchestration
  narrative.py                 "what changed" rules
  textdiff.py / changes.py     sentence-level comparison of two filings (Changes tab)
  watchlist.py                 followed companies, new-filing checks and alerts
  compare.py                   side-by-side comparison by calendar quarter
  support.py                   update check, backup/restore, diagnostics
  whatsnew.py, whatsnew/       release notes, one JSON file per version (app + GitHub page)
  ai_summary.py                AI summaries: facts, prompts, checking, cache
  ai_engines.py                Apple Intelligence, open model (llama.cpp), Claude
  numcheck.py                  checks every number an AI summary writes against its facts
  secretstore.py               API keys, kept out of settings, backups and diagnostics
  news.py                      company news from 8-K filings, expected report dates
  discover.py                  Discover rankings (XBRL frames), just filed, expected this week
  today.py                     Today screen sentences and summary
  earnings_calendar.py         optional confirmed earnings dates (Alpha Vantage, your own key)
  redflags.py                  Beneish M-Score, Altman Z″, accruals
  custom_models.py             add your own model: fetch, check, time, compare
  insiders.py                  insider trades from SEC Form 4
  charts.py                    Plotly charts
  explain.py                   "how to read" guides and glossary
  logos.py                     company logos with monogram fallback
  theme.py                     EarningsPulse look, light/dark palettes
  models.py                    model catalogue, downloads (checksummed), ONNX inference
  server.py                    local engine API used by the Mac app
  report.py                    HTML + PDF reports
  cli.py                       `snapshot` command
tests/                         offline unit tests (pytest)
snapshots/                     committed quarterly snapshots
docs/METHODOLOGY.md            how every number is computed, with references
```

Run the tests: `pip install -r requirements-dev.txt && pytest`.

### Writing release notes

Each release has one notes file, `src/earnings_sentiment/whatsnew/<version>.json`. The app
shows it after the update and the release build turns it into the GitHub release page, so it
is written for users, not developers:

* **title**: a few words on what the release is about ("A front door for your companies").
* **summary**: one or two sentences on why someone would care.
* **highlights**: two to five cards. Each has a **title**, one friendly **text** (benefit
  first, no jargon), an optional **image** from `docs/images/`, and an optional **open**
  target for the Show me button (`today`, `discover`, `alerts`, `portfolio`, `models`,
  `tour`, `palette`, `analyze:<Tab>`, `settings:<section>`).
* **improvements** and **fixes**: short lines, shown under "Also improved and fixed".

Then run `python tools/whatsnew_thumbs.py` so the app has the screenshots offline. A
release without a notes file still publishes, with install instructions only.

---

## Hosting it later (optional)

The app runs unchanged on hosted platforms if you want a public URL:

* **Hugging Face Spaces** (free CPU tier: 2 vCPU, 16 GB RAM, sleeps after 48 h idle)
  has enough memory for FinBERT. Create a *Docker* Space and push this repository;
  set `SEC_USER_AGENT` as a Space secret.
  Docs: <https://huggingface.co/docs/hub/en/spaces-overview>
* **Streamlit Community Cloud**: free, but its memory limit (about 1–2.7 GB) is tight
  for FinBERT. Use it with `requirements.txt` only (dictionary mode).
  Docs: <https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app>

---

## Limitations

* US SEC filers with 10-Q/10-K only (no 20-F/6-K foreign issuers yet).
* Segment and regional revenue are not yet extracted (they need XBRL dimensions).
* Earnings-call transcripts are not included (licensing).
* Health thresholds are generic; tune `THRESHOLDS` in `health.py` for your sectors.

## License

MIT — see [LICENSE](LICENSE). The Loughran-McDonald word lists are © their authors.
The bundled copy comes from the MIT-licensed `pysentiment2` package. The official
dictionary is free for academic use, and commercial use needs a licence from the
authors.
