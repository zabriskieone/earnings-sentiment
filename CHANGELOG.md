# Changelog

Every EarningsPulse release, newest first. The in-app *What's new* sheet and each
[GitHub release page](https://github.com/zabriskieone/earnings-sentiment/releases) show the same notes with pictures.

## 0.10.2: Tell us what you think (2026-12-15)

A Send feedback button in the sidebar opens a short form, with the app and its version already filled in.

- **Send feedback in one click**: Send feedback sits in the sidebar, above Light and Dark mode, and in the command palette (⌘K). It opens a short form on zabriskielabs.com, read by the person who builds the app.
- **Your version, filled in**: The form already says Feedback, EarningsPulse (Mac) and your version, so you only write the message. Nothing else is sent, and your e-mail is used only to reply.
- The web version has the same Send feedback button, in the sidebar and the phone menu

## 0.10.1: A new Guide and a new icon (2026-12-15)

The Guide is now a place you can browse instead of one long scroll, EarningsPulse has a simpler icon, and tables line up properly on Mac, web and phone.

- **A Guide you can browse**: Search charts and terms together, or switch between Start here, Charts, Glossary and FAQ. Pick a chart card to see what it shows, how to read it and what good looks like.
- **A simpler icon**: One pulse line ending in a gold dot for the latest quarter. It stays clear in the Dock, the menu bar and a browser tab.
- **Tables that line up**: On Today and Portfolio the health score, its bar and its change now sit in the same place in every row, right under the Health heading.
- A new FAQ in the Guide: is this advice, where the numbers come from, why a figure can differ from the news
- Tone, health and F-Score are shown as coloured scales with their bands marked
- "Open in Guide" on any chart now lands right on that chart's card
- The pulse line on Today draws smoothly at any window width
- Fixed: Phones: Portfolio and Today tables scroll sideways instead of squeezing, so bars no longer cover the numbers
- Fixed: Phones: the Paste a list row lines up, and button text such as Open Alerts no longer spills out
- Fixed: A failing Windows test in the browser version's setup

## 0.10.0: Reports in the app's look (2026-12-10)

PDF, HTML and CSV reports now look like the app and show the same things, Apple Intelligence is more dependable on Today, and a careful review made several numbers more accurate.

- **Reports in the app's look**: PDF and HTML reports now show what the Analyze screen shows: the key numbers, the verdict, what changed, red flags, health, insider trades and your AI brief, in the same colours and type.
- **A PDF you can share**: A clean, print-ready report with every figure linked to its filing. The CSV is now real numbers for a spreadsheet, one column per measure.
- **A steadier Today summary**: When Apple Intelligence is busy, EarningsPulse now waits and tries again for you. If one sentence doesn't check out, only that sentence is left out, and the card tells you.
- **Liquid Glass, smoother**: The strip at the top of the window is now a soft blur that fades into the page, with no hard edge as you scroll.
- Health scores are stricter: negative equity, or debt against negative cash flow, now counts as weak, not strong
- Fourth-quarter earnings per share now allows for share counts that changed during the year
- Free cash flow and net cash are left blank when a quarter's figure is missing, rather than counted as zero
- AI summaries are checked more strictly: a figure must also match its unit and whether it rose or fell
- Company news skips statements that were mistaken for headlines
- A note under the health scorecard: the thresholds are the same for every industry
- Windows, Linux and Mac users without the app can run EarningsPulse in their browser with one command (see the README)
- Fixed: Apple Intelligence: a busy model is retried automatically, and its errors are no longer all reported as "too long"
- Fixed: Today said "All two of your companies"; it now says "Both"
- Fixed: Intel Macs get a build again, and the app now says it needs macOS 13 (Ventura) or later, which its analysis engine already required

## 0.9.0: AI summaries you can trust (2026-12-09)

Every company now opens with a short brief in plain English, written by AI from the numbers EarningsPulse already checked, and every figure is checked again before you see it.

- **In brief**: A one-line verdict and three or four plain-English points at the top of every company, each tagged with where it came from.
- **What changed, in short**: The Changes tab opens with the two or three things management now says differently, with the real sentences underneath.
- **Free and private, or Claude**: Choose Apple Intelligence or an open model that runs on your Mac for free, or Claude with your own Anthropic key for the best writing.
- **Every number checked**: The AI only sees numbers EarningsPulse worked out. Any figure it writes that doesn't match is left out, and the summary tells you.
- Your week in brief on Today: one paragraph on all the companies you follow
- Write a brief automatically when a followed company files a new report (you can turn this off)
- Updating from 0.8.0 or earlier? What's new now shows everything you skipped

## 0.8.3: Confirmed earnings dates (2026-12-09)

Know exactly when your companies report, not just roughly. Add a free key once and the dates turn from expected to confirmed.

- **Confirmed dates with a free key**: Paste a free Alpha Vantage key in Settings → Data sources. Once a day the app downloads every scheduled US earnings date for the next three months.
- **Before or after the market**: Today, Discover and each company's News tab mark confirmed dates and say whether results come before the market opens or after it closes.
- Without a key nothing changes: dates are estimated from each company's calendar a year earlier
- The key stays on your Mac: not in backups, not in diagnostics

## 0.8.2: Clearer logos, tidier Portfolio (2026-12-09)

Small things that make the app nicer to look at every day.

- **Logos you can actually see**: Company logos now fill their tiles instead of sitting small in the middle, on every screen.
- **A tidier Portfolio**: The compare checkboxes are back to normal and the Alerts card no longer touches the table.
- The "New" tag on a company with unread alerts is now a small amber label
- Fixed: Portfolio: rounded bubbles around the compare checkboxes (a style from the Welcome screen leaked onto them)
- Fixed: Settings: the name and e-mail fields look as they did before 0.8

## 0.8.1: See what's new (2026-12-08)

Updates now tell you what changed, with pictures and a button that takes you straight to each new feature.

- **What's new, after every update**: The first time a new version opens, a short page like this one shows the highlights. Click Show me to try each one.
- **A preview before you update**: When a new version is out, See what's new in the banner shows its highlights before you download.
- **Version history**: Settings → Updates (or ⌘K, "What's new") lists what came in every version, in case you skipped a few.
- Release pages on GitHub now show the same highlights and screenshots
- Fixed: The update banner's buttons respond to clicks again (the strip that lets you drag the window was covering them)

## 0.8.0: A front door for your companies (2026-12-08)

Open the app and see how your companies are doing in a sentence. Then find new ones worth a look, and keep up with everything they announce.

- **Today**: The app now opens on a plain-English summary: who's improving, the latest result in one sentence, who reports next, and what they've announced.
- **Discover**: Rank every company that files with the SEC by growth, margins or profit, see who's expected to report this week, and what was just filed.
- **Company news**: A new News tab on every company: leadership changes, deals, results and more, in plain English, with each press release's headline and tone.
- **Alerts inbox**: Results, new reports, new red flags and company news in one place. You choose which ones also pop up as notifications.
- **A friendly welcome**: New here? Enter your details, pick a few companies, and they're analysed in the background while you look around.
- ⌘1 to ⌘5 now go to Today, Discover, Analyze, Portfolio and Alerts
- Every deep-dive tab is still there, plus News

## 0.7.3 (2026-12-07)

Fixes to 0.7.0; see the 0.7.0 notes.

## 0.7.2 (2026-12-07)

Fixes to 0.7.0; see the 0.7.0 notes.

## 0.7.1 (2026-12-07)

Fixes to 0.7.0; see the 0.7.0 notes.

## 0.7.0: A fresh new look (2026-12-07)

EarningsPulse got a makeover: calmer Harbor colours, charts that are easier to read, glass you can tune, and more tone models, including your own.

- **Harbor colours**: Navy, teal and a touch of amber, in light and dark mode, across the whole app and every chart.
- **Charts that read at a glance**: Each bar shows the slice kept as profit, values sit in the chart header, and bars spring up as you scroll to them.
- **Frosted or Liquid glass**: The sidebar is frosted by default. Prefer more see-through? Pick Liquid; it looks best on macOS 26 or later.
- **More tone models, or bring your own**: Two new finance models in the catalogue, and an Add your own tab that tests any compatible model for speed and agreement.
- Search moved to the top of the sidebar, with the companies you watch right below it
- Settings now has its own sidebar, so everything is one click away
- A tidier install window
- Fixed: 0.7.1: the arrow in the install window points the right way
- Fixed: 0.7.2: hiding a line in a chart no longer squashes the chart
- Fixed: 0.7.2: bank revenue (JPMorgan and others) is read correctly
- Fixed: 0.7.3: bars have no outlines, sparkline dots are round, and Liquid glass no longer covers the window buttons

## 0.6.0: Red flags and insider trades (2026-12-07)

Three new ways to spot trouble early: accounting warning signs, what the people running the company are buying and selling, and the tone of results the moment they're out.

- **Red flags**: Three checks accountants use: signs of earnings manipulation, financial distress, and profit that cash doesn't back up. Each one explains what's driving it.
- **Insider trades**: What directors and officers bought and sold in the last 12 months. Purchases come first, because they tend to say more than sales.
- **Results tone, straight away**: When a company you follow announces results, its press release is scored at once, so you know if the tone rose or fell weeks before the full report.
- Red flags show up on Overview, Health and in your Portfolio
- Banks and insurers are recognised, and the checks that don't suit them are skipped

## 0.5.0: Ready to share with friends (2026-12-07)

Everything you need to hand EarningsPulse to someone else: a short tour, a heads-up when there's a new version, and a way to keep your portfolio safe.

- **A quick tour**: First time in? Six short cards walk you round every screen. Replay it any time from Settings.
- **Jump anywhere with ⌘K**: Type a company or a screen name and press Return. ⌘1 to ⌘5 switch screens without the mouse.
- **Back up your portfolio**: One click saves your companies, alerts and settings to a file you can restore on this Mac or a new one.
- **Know when there's an update**: A small banner tells you when a new version is out, with a direct download for your Mac.
- Bigger text when you want it: ⌘+ and ⌘− or Settings → Appearance
- Clear keyboard focus and VoiceOver labels throughout
- Copy diagnostics (with your name and e-mail removed) if something needs fixing

## 0.4.1: Signed and notarised (2026-12-07)

- The Mac app is signed with a Developer ID and notarised by Apple, so it opens with a double-click.

## 0.4.0: Changes, portfolio, alerts and comparisons (2026-11-24)

- **What changed in the words**: every sentence of the MD&A and risk factors matched against the same quarter last year or last quarter: new, reworded and dropped sentences.
- **Portfolio and alerts**: follow companies in one table, paste a list of tickers, and get a Mac notification when one files new results.
- **Compare companies**: two or three side by side, lined up by calendar quarter.

## 0.3.0: A redesigned Analyze screen (2026-11-24)

- Redesigned Analyze page, Guide and Settings; history of recent analyses; choice of where data is stored.

## 0.2.0: The Mac app (2026-11-24)

- First Mac app: the Tauri shell with the Python engine inside, ONNX tone models (no PyTorch), one-line installer.

## 0.1.0

- The first version: a browser dashboard reading SEC filings for tone and financial health.
