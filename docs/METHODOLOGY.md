# Methodology

This document explains exactly how every number in the dashboard and reports is
produced, with references so each step can be checked. The goal is
**traceability**: any figure can be followed back to a specific SEC filing.

> Hobby research tool. Automated text and ratio analysis of public filings is a
> starting point for your own reading, not investment advice.

---

## 1. Data sources

| Data | Source | Notes |
|---|---|---|
| Company list (ticker → CIK) | `https://www.sec.gov/files/company_tickers.json` | Only companies that file with the US SEC |
| Filing history | `https://data.sec.gov/submissions/CIK##########.json` | 10-Q, 10-K, 8-K; older pages read when needed |
| Financial statements | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | XBRL facts as tagged by the company |
| Narrative text | The 10-Q / 10-K primary document, and Exhibit 99.1 of the Item 2.02 8-K | Downloaded from `www.sec.gov/Archives` |
| Company announcements | 8-K filings in the filing history (their declared items) and Exhibit 99 press releases | News tab, Today, Alerts (since 0.8) |
| Cross-company figures | `https://data.sec.gov/api/xbrl/frames/us-gaap/<tag>/USD/CY####Q#.json` | Discover rankings: one value per company per calendar quarter (since 0.8) |
| Confirmed earnings dates (optional) | Alpha Vantage `EARNINGS_CALENDAR` (CSV, next 3 months), with the user's own free key | Once a day; personal, non-commercial licence (since 0.8.3) |
| Latest filings | `https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent` (Atom) and the daily form indexes under `www.sec.gov/Archives/edgar/daily-index/` | Discover "Just filed" and "Expected this week" (since 0.8) |
| Company logos (display only) | `https://financialmodelingprep.com/image-stock/<TICKER>.png` | Only the ticker is sent; cached in `data/cache/logos`; monogram fallback. Logos are trademarks of their owners |

SEC API documentation: <https://www.sec.gov/search-filings/edgar-application-programming-interfaces>.

**Fair access.** SEC limits automated clients to 10 requests per second and asks
each client to declare a User-Agent containing a name and contact e-mail
(<https://www.sec.gov/os/accessing-edgar-data>). The app throttles itself to at
most about 6–7 requests per second, caches every download on disk, and reads the
User-Agent from the `SEC_USER_AGENT` setting or the sidebar. Nothing personal is
stored in the repository.

**Scope.** Companies that file 10-Q/10-K reports. Foreign private issuers file
20-F/6-K, which are not supported yet.

---

## 2. Which quarters are analysed

1. Every 10-Q and 10-K with a period-of-report date is mapped to a **fiscal
   quarter** using the company's fiscal-year-end (from SEC's submissions data).
   52/53-week calendars are handled by snapping the period end to the nearest
   month (e.g. a period ending 1 July counts as the June quarter).
2. If a quarter was re-filed, the most recent filing is used.
3. The latest *N* quarters (4–12, default 8) are analysed.
4. The **earnings press release** for a quarter is the first 8-K containing
   **Item 2.02 (Results of Operations and Financial Condition)** filed within 70
   days after the quarter ended. Exhibit 99.1 of that 8-K is the press release.

---

## 3. Financial figures

Quarterly values come from the XBRL company facts.

* **Income-statement and cash-flow items** (revenue, net income, operating cash
  flow, ...) are reported as 3-month and/or year-to-date amounts. Direct 3-month
  values are used when present; otherwise the quarter is derived by subtracting
  consecutive year-to-date values that share the same start date (e.g. Q2 =
  6-month − 3-month).
* **Fourth quarter**: 10-K filings report the full year, so Q4 = full year −
  nine months, with each figure taken from the latest filing that reports it (so a
  restated year and its restated nine months are used together).
* **Diluted EPS for Q4** is a ratio, so it is not simply full-year EPS − nine-month
  EPS when the share count moved during the year. EarningsPulse uses, in order: the
  quarter's own reported EPS; Q4 net income ÷ Q4 diluted shares, where Q4's average
  share count is 4 × the full-year average − the first three quarters' averages
  (the year's average is, to a close approximation, the mean of its quarters); and
  only if shares are missing, full-year EPS − nine-month EPS.
* **Balance-sheet items** (cash, debt, equity, ...) are point-in-time values at
  the quarter end.
* **Restatements**: when the same period is reported in several filings, the most
  recently filed value is used.
* **Tag changes**: companies switch XBRL tags over time (for example
  `SalesRevenueNet` → `RevenueFromContractWithCustomerExcludingAssessedTax`), so
  each metric has a list of fallback tags (`financials.py → METRICS`).

Derived metrics: gross/operating/net margin, free cash flow (operating cash flow
− capital expenditure), total debt (long-term + current debt + commercial paper),
net cash (cash + all marketable securities − total debt), current ratio,
debt/equity, trailing-twelve-month (TTM) sums, and quarter-on-quarter (QoQ) and
year-on-year (YoY) growth. Year-on-year comparisons are matched by fiscal
quarter, not by row position, so a missing quarter never shifts the comparison.

**Missing inputs.** A company that never tags capital expenditure (or debt) in its
XBRL data is treated as having none, which is usually the case. A company that
tags it in other quarters but not in this one has a gap: free cash flow (or net
cash) is then left blank for that quarter rather than computed as if it were zero.

**Why YoY matters more than QoQ**: many businesses are seasonal (Apple's December
quarter includes the holiday season), so the "what changed" summary reports both
but treats YoY as the fairer comparison.

**Known gap**: segment and geographic revenue are tagged with XBRL *dimensions*,
which the company-facts API does not include. These are not shown yet.

---

## 4. Text extraction

| Section | 10-Q | 10-K |
|---|---|---|
| MD&A | Part I, Item 2 | Item 7 |
| Risk factors | Part II, Item 1A | Item 1A |

Steps:

1. Convert HTML to text; remove scripts, hidden XBRL headers and **numeric
   tables** (tables where digits make up more than 12% of characters). Tables of
   figures are not prose and would distort word-based scores.
2. Locate the section between its heading and the next item heading. Every
   start heading is paired with the nearest following end heading, and the
   longest span wins, which skips the table of contents.
3. Split into sentences and drop fragments (fewer than 6 words, or mostly
   non-letters, e.g. page footers).
4. Press releases: the forward-looking-statements boilerplate at the end is
   removed.

Headings are matched loosely: some filings split a word across HTML tags (Microsoft's
"RI SK FACTORS"), so stray spaces inside heading words are tolerated.

A 10-Q risk-factor section that only says "no material changes" is short by
design. The summary reports this, and risk sections are compared with the same
quarter a year earlier (the same form type), because 10-K sections list every
risk while 10-Q sections list only changes.

---

## 5. Sentiment

### 5.1 Loughran-McDonald dictionary (always on)

General-purpose sentiment dictionaries misclassify many finance words. "Liability",
"tax" and "cost" are not negative in a 10-K. Loughran and McDonald built word
lists specifically for financial filings.

* Loughran, T. & McDonald, B. (2011). *When Is a Liability Not a Liability?
  Textual Analysis, Dictionaries, and 10-Ks.* Journal of Finance 66(1), 35–65.
  <https://doi.org/10.1111/j.1540-6261.2010.01625.x>
* Word lists: <https://sraf.nd.edu/loughranmcdonald-master-dictionary/>

Computed per document:

* counts of **Positive, Negative, Uncertainty, Litigious, Constraining** words;
* each as a **% of all words**;
* **net tone** = (positive − negative) / (positive + negative), from −1 to +1.

Following Loughran & McDonald (2011), a positive word preceded within three words
by a negation (*no, not, none, neither, never, nobody*) is not counted as
positive.

**Which word list.** By default the app uses the copy of the master dictionary
bundled with the MIT-licensed `pysentiment2` package, so it works offline. To use
the latest official version, download it from the Notre Dame site above and save
it as `data/LoughranMcDonald_MasterDictionary_<year>.csv`. The app picks it up
automatically, and the source in use is printed on every report. Note that the
official dictionary is free for academic use and requires a licence for
commercial use.

Note: MD&A net tone is usually *negative* even for healthy companies, because
words such as "decline", "loss" and "adverse" are common in neutral disclosure.
Track the **change** over time, not the absolute level.

### 5.2 FinBERT (optional, default on when installed)

* Araci, D. (2019). *FinBERT: Financial Sentiment Analysis with Pre-trained
  Language Models.* <https://arxiv.org/abs/1908.10063>
* Model: `ProsusAI/finbert` on Hugging Face — <https://huggingface.co/ProsusAI/finbert>

FinBERT reads each sentence in context and outputs P(positive), P(negative) and
P(neutral). Per document:

* **FinBERT score** = mean over sentences of P(positive) − P(negative), from −1 to +1;
* share of sentences classified positive / negative / neutral;
* the most positive and most negative sentences are kept as **evidence**, shown
  only if clearly signed (score beyond ±0.5).

FinBERT is applied to the MD&A and the press release. It is not applied to risk
factors, because those are negative by design and the dictionary's uncertainty
and litigious measures say more about them. Up to 600 sentences per document are
scored, which covers the whole MD&A of most filings. The model is downloaded
once (about 440 MB) and runs on CPU.

**Other models.** The same scoring applies to every model on the Models screen:
FinBERT-tone (`yiyanghkust/finbert-tone`), DistilRoBERTa
(`mrm8488/distilroberta-finetuned-financial-news-sentiment-analysis`) and, since
0.7, two MIT-licensed DeBERTa models: DeBERTa-v3 Finance
(`mrm8488/deberta-v3-ft-financial-news-sentiment-analysis`, DeBERTa-v3-small
tuned on Financial PhraseBank) and DeBERTa Finance
(`RashidNLP/Finance-Sentiment-Classification`, tuned on four finance datasets).
Each is converted to ONNX by `tools/export_models.py` and must match the original
model's labels on test sentences exactly before it is published. Accuracy figures
on model cards are measured on each model's own training data, so compare models
on your companies rather than on those numbers.

**Your own model (since 0.7).** Models → Add your own accepts an ONNX model with a
fast tokenizer (`tokenizer.json`) and a `config.json`, from Hugging Face, a folder
or a `.zip` link. It is accepted only if its three labels map to positive,
negative and neutral and its inputs are ones the app provides. It is then timed
on 20 sample sentences and its labels are compared with the active model's on the
same sentences ("agreement"). ONNX files hold a graph and weights rather than
code, so loading one does not run code from its author; pickled PyTorch files are
never loaded. Models with different training produce different tone levels:
compare each with its own history, not with another model's numbers.

### 5.3 Tone index (headline number)

**Tone index** = mean of the MD&A score and the press-release score, using
FinBERT when available and LM net tone otherwise. The method in use is printed
next to every tone figure. Scores from different methods are never mixed in one
index.

### 5.4 Why MD&A tone is informative

MD&A tone has been shown to carry information about future performance beyond
the reported numbers:

* Li, F. (2010). *The Information Content of Forward-Looking Statements in
  Corporate Filings—A Naïve Bayesian Machine Learning Approach.* Journal of
  Accounting Research 48(5), 1049–1102.
  <https://doi.org/10.1111/j.1475-679X.2010.00382.x>
* Survey of methods and pitfalls: Loughran, T. & McDonald, B. (2016). *Textual
  Analysis in Accounting and Finance: A Survey.* Journal of Accounting Research
  54(4), 1187–1230. <https://doi.org/10.1111/1475-679X.12123>

---

## 6. Financial health

### 6.1 Scorecard (0–100)

Five pillars, each the average of two metrics. Each metric is scaled linearly
between a *weak* value (score 0) and a *strong* value (score 100) and clamped.

Two ratios need care with signs. Debt / equity and debt / operating cash flow are
"lower is better", so a negative value would otherwise look excellent; it actually
means **negative equity** or **debt against negative operating cash flow**, the
weakest case, and scores 0. FCF / net income is only scored when there is a profit
to convert (two losses would give a positive ratio).

| Pillar | Metric | Weak → 0 | Strong → 100 |
|---|---|---|---|
| Growth | Revenue growth YoY | −10% | +15% |
| Growth | Diluted EPS growth YoY | −20% | +20% |
| Profitability | Operating margin (TTM) | 0% | 30% |
| Profitability | Net margin (TTM) | 0% | 25% |
| Cash generation | FCF margin (TTM) | 0% | 25% |
| Cash generation | FCF / net income (TTM) | 0.5× | 1.2× |
| Liquidity | Current ratio | 0.5 | 2.0 |
| Liquidity | (Cash + all marketable securities) / current liabilities | 0.2 | 1.5 |
| Leverage | Total debt / equity | 3.0 | 0.3 |
| Leverage | Total debt / operating cash flow (TTM, years) | 5.0 | 0.5 |

Overall score = mean of the available pillars. Bands: **Strong** ≥ 75,
**Healthy** ≥ 55, **Mixed** ≥ 40, **Weak** < 40.

These thresholds are **generic rules of thumb chosen for transparency**, not
industry benchmarks. A bank, a utility and a software company have very
different "normal" ratios. They live in `src/earnings_sentiment/health.py →
THRESHOLDS` so you can tune them for your portfolio.

Long-term marketable securities are included in liquidity because, for
cash-rich companies, they are mostly high-grade bonds that can be sold quickly.
For Apple this makes a large difference: its current ratio is about 1.0, but
including all securities roughly doubles the cash cover.

### 6.2 Piotroski F-Score (0–9)

* Piotroski, J. (2000). *Value Investing: The Use of Historical Financial
  Statement Information to Separate Winners from Losers.* Journal of Accounting
  Research 38 (Supplement), 1–41. <https://doi.org/10.2307/2672906>

Nine pass/fail signals (leverage uses long-term debt, as in the paper). The original uses annual data; here they are computed on
a **trailing-twelve-month** basis against the same TTM one year earlier, so the
score refreshes every quarter:

1. Positive return on assets (TTM net income / assets a year ago)
2. Positive operating cash flow (TTM)
3. Return on assets improved
4. Operating cash flow > net income (earnings quality)
5. Long-term debt / assets decreased
6. Current ratio improved
7. No net new shares issued
8. Gross margin improved
9. Asset turnover improved

If a signal's inputs are missing it is reported as "n/a" and the score shows
`score / available`.

### 6.3 Red flags (Health tab, since 0.6)

Three published screens, each originally defined on annual statements. Here they
use the **trailing twelve months** (latest four quarters) against the TTM a year
earlier, with balance-sheet items at the two quarter ends, so they update every
quarter. They are not applied to financial companies (SEC industry codes
6000–6799: banks, insurers, REITs and similar), whose balance sheets work
differently; Beneish and Altman both excluded such firms.

**Beneish M-Score** (earnings manipulation)

* Beneish, M. D. (1999). *The Detection of Earnings Manipulation.* Financial
  Analysts Journal 55(5), 24–36. <https://doi.org/10.2469/faj.v55.n5.2296>

`M = −4.84 + 0.920·DSRI + 0.528·GMI + 0.404·AQI + 0.892·SGI + 0.115·DEPI − 0.172·SGAI + 4.679·TATA − 0.327·LVGI`

| Index | Definition (t = latest TTM, t−1 = a year earlier) |
|---|---|
| DSRI | (receivables / sales)ₜ ÷ (receivables / sales)ₜ₋₁ |
| GMI | gross marginₜ₋₁ ÷ gross marginₜ |
| AQI | (1 − (current assets + net PP&E) / total assets)ₜ ÷ same ₜ₋₁ |
| SGI | salesₜ ÷ salesₜ₋₁ |
| DEPI | depreciation rateₜ₋₁ ÷ depreciation rateₜ, rate = D&A / (D&A + net PP&E) |
| SGAI | (SG&A / sales)ₜ ÷ (SG&A / sales)ₜ₋₁ |
| TATA | (net income − operating cash flow)ₜ ÷ total assetsₜ |
| LVGI | ((current liabilities + long-term debt) / total assets)ₜ ÷ same ₜ₋₁ |

Scores **above −1.78** are flagged (the cut-off Beneish and colleagues used; other
published cut-offs range from −1.49 to −1.89 depending on the cost of each kind
of error). DSRI, SGI and TATA are required; if up to three of the other indexes
cannot be computed from SEC data they are set to their neutral value (1, or 0 for
TATA) and listed as "assumed". Fast-growing companies can exceed the cut-off on
growth alone (SGI), so the Health tab shows each index's contribution.

**Altman Z″-Score** (financial distress)

* Altman, E. I. (1968). *Financial Ratios, Discriminant Analysis and the
  Prediction of Corporate Bankruptcy.* Journal of Finance 23(4), 589–609.
  <https://doi.org/10.1111/j.1540-6261.1968.tb00843.x> The Z″ variant used here
  is Altman's later model for non-manufacturers, which uses the **book value** of
  equity, so no share price is needed.

`Z″ = 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4`, with X1 = working capital / total
assets, X2 = retained earnings / total assets, X3 = operating income (TTM, as
EBIT) / total assets, X4 = book equity / total liabilities. Zones: **safe above
2.6, grey 1.1–2.6, distress below 1.1**. This model has **no constant**: the
+3.25 sometimes seen with it belongs to Altman's separate emerging-markets version
(EM score), whose scores map to bond ratings and are not compared with 2.6 / 1.1
([summary](https://en.wikipedia.org/wiki/Altman_Z-score)). Total liabilities fall back to
"liabilities and equity − equity" when a filer doesn't tag them; missing
retained earnings count as zero and are noted.

**Accruals** (earnings quality)

* Sloan, R. G. (1996). *Do Stock Prices Fully Reflect Information in Accruals
  and Cash Flows about Future Earnings?* The Accounting Review 71(3), 289–315.

`accruals = (net income − operating cash flow) / average total assets`, TTM,
using the cash-flow statement rather than Sloan's balance-sheet changes, which
Hribar and Collins showed are contaminated by mergers and discontinued operations
(Hribar, P. & Collins, D. W. (2002). *Errors in Estimating Accruals: Implications
for Empirical Research.* Journal of Accounting Research 40(1), 105–134.
<https://doi.org/10.1111/1475-679X.00041>). Sloan
ranked companies rather than using a cut-off; EarningsPulse flags accruals
**above 10% of assets** as a rule of thumb.

### 6.4 Insider trades (Insiders tab, since 0.6)

* Lakonishok, J. & Lee, I. (2001). *Are Insider Trades Informative?* Review of
  Financial Studies 14(1), 79–111. <https://doi.org/10.1093/rfs/14.1.79>

Every Form 4 the company's directors, officers and 10% owners filed in the last
12 months is read (the most recent 200 at most) from SEC EDGAR. Only
non-derivative transactions coded **P** (open-market or private purchase) and
**S** (sale) count as trades; grants (A), option exercises (M), tax withholding
(F), gifts (G) and other codes are only counted. Sales are marked **planned**
when the form's Rule 10b5-1 checkbox (added in 2023) is ticked or a footnote
mentions a 10b5-1 plan. Purchases are shown first because Lakonishok and Lee
found insider purchases predicted returns while sales showed no clear
predictive power. "Cluster buying" means three or more insiders bought.

### 6.5 Early press-release tone (Portfolio alerts, since 0.6)

When a Portfolio company files an earnings 8-K (Item 2.02), its Exhibit 99.1 is
scored straight away with the tone model of the company's last analysis (or the
word list when no model is installed) and compared with the previous earnings
release. "Up" or "down" means a change of more than 0.05 on the −1 to +1 scale.
The full analysis follows when the 10-Q or 10-K is filed. Exhibits are found by
name, or by the document type (EX-99.1) declared in the SEC filing index.

### 6.6 Company news (News tab, Today, Alerts; since 0.8)

Companies must file a Form 8-K within four business days of major events, and
each 8-K declares which "items" it covers (Form 8-K, General Instructions B.1 and
the item list: <https://www.sec.gov/files/form8-k.pdf>). EarningsPulse reads the
items from the SEC filing list, names each announcement after its most
consequential item in plain English (for example 2.02 "Results announced", 5.02
"Director or officer change", 4.02 "Past financial statements can't be relied on"),
and marks as **important** the items that usually matter most to investors:
bankruptcy (1.03), cybersecurity incidents (1.05), accelerated debt (2.04),
restructuring (2.05), impairments (2.06), delisting notices (3.01), auditor
changes (4.01), non-reliance on past statements (4.02) and changes in control
(5.01). Item 9.01 (exhibits) is never shown on its own. When an 8-K carries a
press release (Exhibit 99), its first title-like line is shown as the headline
and, for the newest few, its tone is scored like the earnings release in 6.5.
This is the companies' own disclosure, not media coverage.

Since 0.8, the filing check raises a **news** alert for each new 8-K that isn't a
results release, and a **red flag** alert when a followed company's new
analysis shows a red flag (6.3) it didn't have in the previous one.

### 6.7 Expected report dates (since 0.8)

Companies keep a steady reporting calendar. The next results date is estimated
as the date of the matching results 8-K (Item 2.02) a year earlier plus 364
days, which keeps the same weekday. Without results 8-Ks, 10-Q/10-K filing
dates are used instead. Dates are always labelled "expected" and can move by a
few days. Discover's "Expected this week" uses the SEC daily form index for the
same weekdays a year earlier: large companies that filed a 10-Q or 10-K then are
listed as likely to report.

There is no official, central US earnings calendar: the SEC does not publish
future reporting dates and each company announces its own. Since 0.8.3, a free
Alpha Vantage key (Settings → Data sources) adds **confirmed** dates: their
`EARNINGS_CALENDAR` endpoint returns every scheduled US earnings report for the
next three months in one CSV request
(<https://www.alphavantage.co/documentation/#earnings-calendar>), downloaded at
most once a day. Confirmed dates replace the estimates wherever they exist, with
"before the market opens" or "after the market closes" when the calendar says
so. The free key is licensed for personal, non-commercial use
(<https://www.alphavantage.co/terms_of_service>), which is why it is optional and
each person's own. The key is stored in `secrets.json` in the data folder, never
in settings, backups or diagnostics, and is sent only to alphavantage.co.

### 6.8 Discover rankings (since 0.8)

Rankings use the SEC's XBRL frames API, which returns one reported value per
company for a calendar period (the fact that best fits the calendar quarter).
The latest quarter used is the most recent calendar quarter that ended at least
50 days ago, so most 10-Qs (due 40–45 days after the quarter) are in.
Revenue is the largest of the common revenue tags a company reported
(RevenueFromContractWithCustomerExcludingAssessedTax, Revenues, SalesRevenueNet,
RevenuesNetOfInterestExpense).

| Ranking | Measure | Filters |
|---|---|---|
| Growth | Revenue vs the same calendar quarter a year earlier | Year-ago revenue at least $50M |
| Margins | Gross profit ÷ revenue, change in percentage points | Companies that tag GrossProfit; margins between −100% and 100% |
| Profit | Net income vs a year earlier | Profitable in both quarters; year-ago profit at least $10M and 2% of revenue |

**Large companies** are the 500 with the most revenue in the latest quarter.
S&P 500 membership is S&P Dow Jones Indices' own data with no free official
list, so a size rule anyone can check is used instead.

---

## 7. "What changed" summary

Rule-based statements, each tied to a number shown elsewhere:

* revenue and EPS growth (YoY and QoQ);
* gross and operating margin change, called out when ≥ 50 basis points;
* TTM free cash flow and its ratio to net income;
* net-cash change versus a year ago; buybacks;
* tone change versus last quarter and a year ago, called out when ≥ 0.05;
* uncertainty-word share in MD&A versus a year ago, called out when the relative
  change is ≥ 15%;
* risk-factor section length versus a year ago (≥ 15%), or "no material changes";
* health-score change, called out when ≥ 3 points.

**Overall direction** counts positive and negative signals: **Improving** if
positives exceed negatives by 3 or more, **Deteriorating** if the reverse, else
**Stable / mixed**.

---

## 8. Text changes (Changes tab)

The MD&A or risk-factor section of a filing is split into sentences and matched
against the same section of an earlier filing (the same fiscal quarter a year
before by default, so a 10-Q is compared with a 10-Q and a 10-K with a 10-K).

1. **Normalise** each sentence: lower case, punctuation removed, and numbers,
   percentages, years and dates replaced by placeholders. "Net sales rose 8% in
   2025" and "Net sales rose 12% in 2026" become the same sentence, so routine
   figure updates do not count as changes.
2. **Exact matches** after normalisation are *carried over*.
3. Remaining sentences are compared word by word (`difflib.SequenceMatcher`);
   the best pairs with similarity ≥ 0.72 are *reworded*. A rewording that
   changes at most two words and adds no cautionary language is *minor*.
4. Unmatched sentences in the new filing are *new*; unmatched sentences in the
   old filing were *dropped*.

Each new or reworded sentence is tagged with the Loughran-McDonald categories it
contains (negative, uncertainty, litigious, constraining, positive) and, for the
MD&A, scored by the active tone model. *Notable* rows contain cautionary words or
have a model tone of at least ±0.5.

The share of sentences new or substantively reworded is described as light
(< 20%), usual (20–55%) or heavy (≥ 55%). These bands were calibrated on Apple
and Microsoft 10-Q/10-K filings from 2025–26, where year-on-year MD&A changes
ranged from about 30% to 52%; they are a rough guide, not a statistical test.

Why it matters: Cohen, Malloy & Nguyen, "Lazy Prices", *Journal of Finance*
75(3), 2020, pp. 1371–1415 (<https://doi.org/10.1111/jofi.12885>) found that most
reports repeat the previous year's wording, and that firms which change it
substantially see lower future returns and more negative news.

## 9. Comparing companies

Fiscal years differ, so each quarter is placed in the **calendar quarter that
contains its midpoint** (period end minus 45 days). Apple's quarter ending 26 Sep
and Microsoft's ending 30 Sep both fall in Jul–Sep; NVIDIA's quarter ending in late
July (May–July) falls in Apr–Jun. The head-to-head table uses each company's
latest analysed quarter and stars the strongest value per row (lowest for debt to
equity, ignoring negative equity).

## 10. AI summaries (since 0.9)

AI summaries are optional (Settings → AI summaries, off by default). They are written by one of
three engines the user chooses:

| Engine | Where it runs | Cost | Notes |
|---|---|---|---|
| Apple Intelligence | On the Mac (Apple's Foundation Models framework, macOS 26 with Apple Intelligence on) | Free | A small Swift helper bundled with the Apple-silicon app talks to the system model. Its context window is small, so it gets the compact facts. |
| Open model | On the Mac (Microsoft Phi-4-mini, MIT licence, 4-bit GGUF, run with llama.cpp) | Free | Apple-silicon Macs; downloaded once (2.49 GB) from a pinned Hugging Face revision and checked against its SHA-256. |
| Claude | Anthropic's API, with the user's own key | Billed to the key | Claude Opus 5.5 by default (Sonnet 5.5 and Haiku 5.5 selectable); structured JSON output; the numbers and the selected sentences are sent to Anthropic. |

**What the AI sees.** Never the whole filing. It gets the facts EarningsPulse already computed for the
quarter (the KPIs with each change's direction written out, the "what changed" findings of §7, the red-flag
checks, insider totals) and a few of the sentences that drove the tone score. For "what changed in the
text" it gets numbered added, removed and reworded sentences from §8. For the weekly brief on Today it gets
each followed company's one-line summary, the expected report dates and recent announcements.

**Instructions.** Use only the facts given; every number must appear in them (rounding allowed); no invented
numbers, dates, names, reasons or forecasts; keep each fact's direction; no investment advice.

**Checking.** Every figure the AI writes (percentages, amounts, scores, counts) must match a figure in the facts
it was given, allowing for the rounding a person would do ("105.9%" may be written "106%", "$46.7B" as "$47
billion"); dates must be dates the facts mention. Fiscal-period labels, years and 8-K item numbers are not
treated as figures. A figure must also be the same *kind* (a percentage only matches a percentage, an amount an amount; points
and plain numbers may stand for each other; "75 cents of each dollar" counts as 75%), and when both the summary
and the facts say which way it moved ("rose", "fell", or a + / − sign), the directions must agree. Numbers
written as words ("seven percent") are read, and "doubled", "tripled" and "halved" must match a change of
about that size. A point that fails is dropped; a headline that fails is replaced by the app's own one-line
verdict; on Today, sentences that fail are dropped and the rest kept. The summary says when something was
left out.

**Cache.** A summary is stored per facts, kind, engine and model, so the same analysis is never summarised (or
billed) twice; "Rewrite" asks again.

**Estimated Claude cost** shown in Settings assumes about 12,000 input and 900 output tokens per brief at
Anthropic's list prices (Opus 5.5 $4 / $20, Sonnet 5.5 $2 / $10, Haiku 5.5 $0.10 / $0.50 per million input /
output tokens); the actual cost is shown under each summary.

---

## 11. Limitations

* Word counts and language models measure *how management writes*, which
  companies manage carefully. Treat tone as one signal among many.
* XBRL tagging varies between companies. Unusual tags may leave some metrics
  blank ("n/a") rather than guessed.
* Q4 values are derived (full year − nine months; EPS as above) and can differ slightly
  from figures a company quotes in its press release.
* Earnings-call transcripts are not included (licensing). The prepared remarks
  and analyst Q&A often carry the strongest tone signal.
* Scorecard thresholds are the same for every industry; compare a company with its
  own history and with companies in its sector.
* Tone and wording changes are linked to later performance in published research
  (§5.4, §8), but EarningsPulse's own scores have not been tested as a predictor
  of share prices.
* The red-flag screens were estimated on annual data from specific samples
  (Beneish: 1982–1992 manipulators; Altman: US companies). Applied to trailing
  quarters and to today's companies they are screens, not predictions.
