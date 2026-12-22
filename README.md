<img src="desktop/src-tauri/icons/128x128@2x.png" alt="" width="88" align="left">

# EarningsPulse

**Sentiment and health from every quarterly result.** A free [Zabriskie Labs](https://zabriskielabs.com) app.
<br clear="left">

[![tests](https://github.com/zabriskieone/earnings-sentiment/actions/workflows/tests.yml/badge.svg)](https://github.com/zabriskieone/earnings-sentiment/actions/workflows/tests.yml)

EarningsPulse reads what US companies file with the SEC every quarter and tells you, in plain English,
whether things are getting better or worse, and why. It is a free Mac app, and the same app runs in your
browser on Mac, Windows or Linux.

**Try it now, nothing to install: [earningspulse.zabriskielabs.com](https://earningspulse.zabriskielabs.com)**

![EarningsPulse Today screen](docs/images/app-today-light.png)

For every company that files 10-Q and 10-K reports with the SEC, it shows:

* **Tone**: is management's language in the MD&A and the earnings press release getting more
  confident or more cautious? Scored sentence by sentence with the Loughran-McDonald finance
  dictionary and an AI model you choose, running on your own computer.
* **Financials**: revenue, earnings per share, margins, cash flow and the balance sheet, each
  compared with the previous quarter and the same quarter a year earlier.
* **Health**: a transparent 0–100 scorecard, the Piotroski F-Score, and three red-flag screens
  (earnings manipulation, financial distress, earnings quality).
* **What changed**: the sentences management added, reworded or dropped since last year, insider
  trades, and the company's 8-K announcements.
* **Your companies**: a Today summary, a Portfolio table, alerts when they file, Discover rankings
  across every SEC filer, and side-by-side comparisons.
* **AI summaries** *(optional)*: a short brief for each company, written by Apple Intelligence or an
  open model on your Mac, or by Claude with your own key. Every number the AI writes is checked
  against the filing before you see it.

Every figure links back to the filing it came from.

> **Disclaimer**: a hobby research tool. Automated text and ratio analysis of public filings is not
> investment advice. Check figures against the linked filings.

---

## Get EarningsPulse

### Mac app (recommended on a Mac)

Open **Terminal** and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/zabriskieone/earnings-sentiment/main/install-app.sh | bash
```

It downloads the latest version for your Mac (Apple silicon or Intel; macOS 13 Ventura or later), puts
**EarningsPulse** in Applications and opens it. Run it again to update.

Or download the disk image straight away: **[Apple silicon](https://zabriskielabs.com/download/earningspulse/arm64)** ·
**[Intel](https://zabriskielabs.com/download/earningspulse/x64)** (always the latest version; also on the
[releases page](https://github.com/zabriskieone/earnings-sentiment/releases/latest)), open it and drag the app to Applications. The app is signed
and notarised by Apple. Updates are announced inside the app.

### In your browser (Mac, Windows, Linux)

The same app, opened in your browser and running on your own computer. It needs **Python 3.10 or newer**
([python.org](https://www.python.org/downloads/); on Windows tick *Add python.exe to PATH*).

**Mac or Linux**, in Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/zabriskieone/earnings-sentiment/main/install.sh | bash
```

**Windows**, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/zabriskieone/earnings-sentiment/main/install.ps1 | iex
```

The installer copies EarningsPulse to `~/EarningsPulse` (`%USERPROFILE%\EarningsPulse` on Windows), sets up
a private Python environment there, asks whether to download the FinBERT model and for your name and e-mail
(the SEC requires them), and opens the app in your browser. The first run takes a few minutes; later runs
start in seconds with `start.sh`, `start.bat` or, on a Mac, by double-clicking `Start EarningsPulse.command`.

Good to know:
* Everything stays in that folder. Your name and e-mail are saved in its `.env` file and sent only to sec.gov.
* The app's screens are built with [Node.js](https://nodejs.org) if you have it, or downloaded from the
  latest release if you don't.
* The address includes a private key (`?token=…`) so other web pages can't reach the app. Use the link the
  script opens.
* Not available in the browser: Mac notifications and Apple Intelligence. The open AI model needs an
  Apple-silicon Mac. Claude (with your own key) works everywhere.
* To remove it, delete the folder.

Prefer to read before you run? The scripts are short: [`install.sh`](install.sh), [`install.ps1`](install.ps1),
[`start.sh`](start.sh), [`start.bat`](start.bat).

### Web version

The hosted web version is at **[earningspulse.zabriskielabs.com](https://earningspulse.zabriskielabs.com)**: nothing to
install, and your followed companies stay in your own browser. A company's first analysis takes a few minutes;
after that it opens in seconds for everyone. AI summaries are in the Mac app only.

To host the web version yourself (your followed companies stay in each visitor's browser; AI summaries
are off):

```bash
git clone https://github.com/zabriskieone/earnings-sentiment.git && cd earnings-sentiment
```
```bash
echo 'SEC_USER_AGENT="Your Name you@example.com"' > .env && docker compose up --build
```

Then open <http://localhost:8080>. [`packaging/web/`](packaging/web) has the Google Cloud Run setup used for
the hosted version.

---

## First steps

1. **Your SEC identity.** The SEC asks every app that downloads filings for a name and e-mail. It is only
   sent to sec.gov.
2. **A tone model** (Models screen). FinBERT is a good default:

   | Model | Download | Best for |
   |---|---|---|
   | [FinBERT](https://huggingface.co/ProsusAI/finbert) | 406 MB | A reliable default for MD&A and press releases |
   | [FinBERT-tone](https://huggingface.co/yiyanghkust/finbert-tone) | 408 MB | The formal language of 10-Q and 10-K reports |
   | [DistilRoBERTa Fast](https://huggingface.co/mrm8488/distilroberta-finetuned-financial-news-sentiment-analysis) | 306 MB | Quick scans and Intel Macs (about 2× faster) |
   | [DeBERTa-v3 Finance](https://huggingface.co/mrm8488/deberta-v3-ft-financial-news-sentiment-analysis) | 419 MB | A second opinion from a modern architecture |
   | [DeBERTa Finance (4 datasets)](https://huggingface.co/RashidNLP/Finance-Sentiment-Classification) | 645 MB | Mixed sources: news, social posts, auditor text |

   You can also **add your own**: a Hugging Face model, a folder or a link to a zip. EarningsPulse checks its
   labels, times it and compares it with your current model before you use it. Without a model, tone is
   scored with the finance dictionary only.
3. **Follow a few companies** on the Welcome screen. Each is analysed in the background (about a minute the
   first time, seconds after that).
4. **AI summaries** *(optional)*, in Settings → AI summaries: Apple Intelligence (free, private, macOS 26),
   an open model on your Mac (Microsoft Phi-4-mini, free, about 2.5 GB, Apple silicon), or Claude with your
   own Anthropic key (best writing, a few cents a summary).

New to earnings reports? The **Guide** has a plain-English primer and glossary, and every chart has
*How to read this chart*.

---

## The screens

**Today** opens first: how the companies you follow are doing, the latest result in one sentence, who
reports next, and what they've announced.

![Today, dark mode](docs/images/app-today-dark.png)

**Discover** ranks every company that files with the SEC by revenue growth, gross-margin change or profit
growth, and shows who is expected to report this week and what was just filed.

![Discover](docs/images/app-discover.png)

**Analyze** is the deep dive on one company. Every company has these tabs:

| Tab | Shows |
|---|---|
| **Overview** | Key numbers with year-on-year change, what changed, revenue and tone, and the AI brief |
| **Financials** | Revenue and profit, growth, margins, cash flow and buybacks, net cash vs debt, the quarterly table |
| **Sentiment** | Tone by document and method, word categories, risk-factor length, and the sentences behind each score |
| **Changes** | New, reworded and dropped sentences in the MD&A or risk factors vs a year ago or last quarter |
| **Health** | Pillar scores, the health trend, Piotroski F-Score, red flags (Beneish, Altman Z″, accruals) |
| **Insiders** | Insider purchases and sales from Form 4 over the last 12 months, purchases first |
| **News** | 8-K announcements in plain English, press-release headlines and tone, the next expected report |
| **Sources** | Links to every filing used and a summary of the method |

Reports can be saved as **PDF**, **HTML** (interactive charts, works offline) or **CSV**.

![Analyze screen](docs/images/app-analyze-light.png)

![AI In brief](docs/images/app-ai-brief.png)

![Health tab](docs/images/app-health-light.png)

![Changes tab](docs/images/app-changes.png)

![Red flags](docs/images/app-redflags.png)

**Portfolio** lists the companies you follow with their verdict, health, tone, growth, margins, F-Score and
red flags. Tick two or three to **compare** them, lined up by calendar quarter.

![Portfolio](docs/images/app-portfolio.png)

![Compare companies](docs/images/app-compare.png)

**Alerts** collects results, new reports, new red flags and company announcements.

![Alerts inbox](docs/images/app-alerts.png)

Press **⌘K** (Ctrl+K on Windows and Linux) to jump to any company, screen or setting; **⌘1–5** for the main
screens; **⌘+ / ⌘−** for text size.

---

## How the numbers are worked out

The full method, with every formula and reference, is in [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

**Data** (all free and official):
* [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces): XBRL financial
  data, 10-Q/10-K text (MD&A and risk factors), 8-K announcements and press releases (Item 2.02, Exhibit 99.1),
  Form 4 insider trades.
* Company logos: a public image URL from Financial Modeling Prep, by ticker. Only the ticker is sent, and a
  letter tile is shown when there is none.
* Confirmed earnings dates *(optional)*: [Alpha Vantage](https://www.alphavantage.co/support/#api-key) with your
  own free key. Otherwise dates are estimated from each company's calendar a year earlier.

**Methods**:
* Loughran & McDonald (2011), *Journal of Finance* 66(1): finance sentiment word lists. <https://doi.org/10.1111/j.1540-6261.2010.01625.x>
* Araci (2019), *FinBERT*: <https://arxiv.org/abs/1908.10063>
* Piotroski (2000), *Journal of Accounting Research* 38: F-Score. <https://doi.org/10.2307/2672906>
* Beneish (1999), *Financial Analysts Journal* 55(5): M-Score. <https://doi.org/10.2469/faj.v55.n5.2296>
* Altman (1968), *Journal of Finance* 23(4), and Altman's Z″ model for non-manufacturers (book values, no
  constant; safe above 2.6, distress below 1.1). <https://doi.org/10.1111/j.1540-6261.1968.tb00843.x>
* Sloan (1996), *The Accounting Review* 71(3): accruals and earnings quality.
* Lakonishok & Lee (2001), *Review of Financial Studies* 14(1): insider trades. <https://doi.org/10.1093/rfs/14.1.79>

**What the tone score is, and isn't.** Research has linked MD&A tone (Li 2010,
[doi](https://doi.org/10.1111/j.1475-679X.2010.00382.x)) and changes in filing wording (Cohen, Malloy & Nguyen
2020, *Lazy Prices*, [doi](https://doi.org/10.1111/jofi.12885)) to later performance. EarningsPulse *describes*
tone and wording; its own scores have not been tested as a predictor of share prices.

**Limitations**:
* US SEC filers with 10-Q/10-K reports only (no 20-F/6-K foreign issuers yet).
* The health thresholds are the same for every industry, so compare companies within a sector.
* Segment and regional revenue aren't extracted yet. Earnings-call transcripts aren't included (licensing).

**Privacy**: analyses run on your computer (or the web server for the hosted version). Filings come straight
from the SEC. Nothing about you or your companies is sent anywhere else, except what you choose: Claude
summaries send the facts of a filing to Anthropic, and the optional earnings calendar sends your key to
Alpha Vantage.

---

## For developers

```bash
git clone https://github.com/zabriskieone/earnings-sentiment.git && cd earnings-sentiment
```
```bash
python -m venv .venv && source .venv/bin/activate
```
```bash
pip install -r requirements.txt -r requirements-dev.txt && pip install -e .
```

Run the engine and the app's screens with live reload (two terminals):

```bash
python -m earnings_sentiment.server --token dev
```
```bash
cd desktop && npm ci && npm run dev
```

Then open <http://localhost:1420/?token=dev>. The Mac app itself: `cd desktop && npm run tauri dev`
(needs [Rust](https://rustup.rs) and Xcode command-line tools).

Checks (the same ones CI runs):

```bash
pytest
```
```bash
cd desktop && npx tsc --noEmit
```

Save a dated snapshot of a company for your own records (CSV history, JSON summary, HTML and PDF report):

```bash
python -m earnings_sentiment snapshot AAPL MSFT
```

Check whether tone has said anything about later share prices for your companies (you supply a CSV of daily
closes; the script explains its limits): `python tools/backtest_tone.py --prices prices.csv AAPL MSFT NVDA ...`

**Project layout**

```
desktop/                       the app: React screens (src/) + Mac shell (src-tauri/)
src/earnings_sentiment/        the engine (Python)
  server.py                    the API the app talks to; web.py adds the hosted mode
  edgar.py                     SEC client (rate-limited, cached)
  periods.py / financials.py   fiscal quarters (52/53-week years) and the quarterly table (Q4, TTM, YoY)
  textextract.py / sentiment.py / models.py   filing text, tone scoring, ONNX models
  health.py / redflags.py      scorecard, Piotroski F-Score, Beneish, Altman Z″, accruals
  analysis.py / narrative.py   one company's analysis and its "what changed"
  textdiff.py / changes.py     sentence-level comparison of two filings
  news.py / insiders.py        8-K announcements, Form 4 trades
  discover.py / today.py / watchlist.py / compare.py   Discover, Today, followed companies, Compare
  ai_summary.py / ai_engines.py / numcheck.py          AI summaries and their number check
  report.py / charts.py        PDF, HTML and CSV reports; charts
  whatsnew/                    release notes, one file per version
packaging/                     Mac build (engine.spec, apple-ai/) and the web deploy (web/)
tools/                         model export, release notes, What's new thumbnails, tone backtest
tests/                         offline tests (pytest)
docs/METHODOLOGY.md            how every number is computed
```

**Dependencies**: `requirements.txt` lists what EarningsPulse needs; installs (start scripts, Docker, the Mac
build) use `requirements.lock`, which pins exact versions for every platform. After changing `requirements.txt`,
run `uv pip compile requirements.txt --universal --python-version 3.10 -o requirements.lock`.

**Release notes** live in `src/earnings_sentiment/whatsnew/<version>.json`. The app shows them after an
update and the release build turns them into the GitHub release page; see any existing file for the format,
then run `python tools/whatsnew_thumbs.py`. Every version is listed in [CHANGELOG.md](CHANGELOG.md).

---

## License

MIT, see [LICENSE](LICENSE). The Loughran-McDonald word lists are © their authors. The bundled copy comes
from the MIT-licensed `pysentiment2` package; the official dictionary is free for academic use, and commercial
use needs a licence from the authors.
