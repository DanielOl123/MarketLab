# MarketLab — research MVP

Personal multi-market research terminal. Read-only market data and simulated trading; no live orders or brokerage credentials stored. As of v0.9.24, the dedicated Polymarket strategy scanner (Order Flow / Volume Breakout) has been retired; the ordinary chart and indicator workspace remains available. This is a prototype, not a production-ready cloud service.

## Free cloud deployment (Render)

[Deploy MarketLab to Render](https://render.com/deploy?repo=https://github.com/DanielOl123/MarketLab)

This repository includes a single free Docker web service in render.yaml. Sign in to Render with GitHub, review the plan (Free only), and enter a unique MARKETLAB_PASSWORD at least 16 characters long in the Blueprint setup. Do not commit the password or add it to the Dockerfile. Do not add a payment method if you want to avoid overage billing. If Render requires a payment method, stop rather than accept paid services.

Open the assigned HTTPS URL. Browser authentication: username from MARKETLAB_USERNAME (defaults to marketlab), password the value you entered. The public /health endpoint reveals only service status. On Render, the application fails closed if the password is missing or too short. Optional MARKETLAB_ALLOW_PIN=1 permits a short password of at least four characters only for a personal demonstration, not for accounts with secrets. Five failed credential submissions trigger a global 15-minute cooldown; the in-memory counter resets on restart and can temporarily lock out the owner. Use a unique long password before adding brokerage credentials. No database or paid disk is provisioned. The service has an in-process 120 API requests/minute cap and 8 MiB POST body cap for the MVP. These are resource guardrails, not comprehensive production security. Free service sleeps when idle; browser watchlists remain device-local; IBKR gateway is not deployed. Cloud and external provider integration still need testing.

## Quick start

Python 3.11+ (3.12 recommended):

```sh
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. The demo loads automatically. The Dockerfile is included; `docker build -t marketlab .` and `docker run --rm -p 127.0.0.1:8000:8000 marketlab` expose it locally only.

**Do not publish this development service to the open internet without authentication, request-size and rate limiting.** For private access from any network, deploy behind authenticated HTTPS (e.g. private VPN or access proxy) and set resource limits.

## Public chart workspace (v0.5)

MARKETLAB_PUBLIC=1 disables login explicitly; only public Kraken and Polymarket data are exposed. IBKR and the demo endpoint are blocked in this mode, as are strategy simulations. Do not configure broker credentials on a public service. The old authenticated mode is still available by removing this flag. Live charts poll while the page is visible (Kraken 5s, Polymarket 10s; historical Polymarket observations cached for 30s and midpoint marked with a yellow dot). This is polling, not tick-by-tick streaming. A temporary current midpoint may be appended to the sampled series and used by indicators. Custom intervals: 1–1440 minutes, 1–365 days, 1–52 weeks, 1–12 calendar months, subject to available history. Native and aggregated time bars use UTC; provider history length is limited. The current Kraken candle is incomplete until its close. No fabricated Polymarket OHLC/volume. Indicator formulas are restricted expressions, not arbitrary Python or Pine. Settings and layout are browser-local.

## Simplified chart workspace (v0.4)

The main UI exposes Kraken, Polymarket and IBKR only. Search by symbol or market question, click a result, and select a timeframe. Kraken defaults to BTC/USD; IBKR requires an authenticated gateway and permissions. Historical price observations from Polymarket are shown as a line in percent, not candles. Drag the chart to pan, drag the bottom/right axis to scale time/price independently, use wheel/pinch for time zoom or the on-screen X/Y controls. Drag panel handles to reorder the responsive grid; arrow buttons are an accessible alternative. Layout, watchlist and indicator selections are browser-local. The backtest engine and API remain in the repository; the old demo, CSV, replay and strategy panels are not shown in the simplified UI.

## Implemented

- Kraken public REST closed OHLC bars (up to 719 completed bars per request). Reload manually for updated history; no streaming.
- Polymarket Gamma search by text and CLOB sampled price history, shown as a line. No fabricated OHLC or volume; internally observations are represented as equal OHLC with placeholder zero volume, so volume/range indicators are not meaningful. Zero-price observations omitted because current engine requires positive prices. No execution backtesting for this source until genuine trade/quote history and binary settlement are implemented.
- IBKR historical adapter to an authenticated Client Portal gateway; not tested with an account. Set IBKR_GATEWAY_URL to the server-side trusted base including /v1/api (e.g. https://localhost:5000/v1/api if running the gateway locally). If required, set IBKR_CA_BUNDLE to a trusted CA file. Authentication/session renewal and subscriptions are your responsibility. No bypass of TLS verification. The final bar is dropped conservatively. CSV import works independently of the gateway.
- Responsive Canvas candlestick/line charts, custom indicator overlays or separate panes, watchlists stored locally, replay cursor, UTC date jump, 1x/5x/10x playback.
- Strategy expressions, custom indicator formulas and 10 presets, next-open long/flat backtest, transaction cost assumptions, equity curve, trade list and CSV export, strategy JSON import/export.
- Supports 20 indicator definitions and 50,000 rows per request as deliberate MVP resource guardrails. No paid feature tiers.

## Example strategy

Entry: crossup(ema(close, 12), ema(close, 26))

Exit: crossdown(ema(close, 12), ema(close, 26))

Custom indicator: name momentum, expression roc(close, 10). Reference it in entry as momentum > 2. Combine expressions with parentheses and & or |. lag(x,n) accepts positive integer periods only. Formula language is a restricted AST, not full Python, Pine Script or TA-Lib. RSI/ATR recursive smoothing may differ from other platforms. Only earlier defined custom indicators can be referenced.

Backtest uses revealed bars only. Signals at close, fill at next bar open; one all-in fractional long position; no leverage/shorts, liquidity model, bid/ask history, partial fills, dividends, split adjustments or funding. Remaining positions marked at last close. Profit factor is null if no losses; win rate uses closed trades only. Sharpe is a simple zero-risk-free-rate annualized per-bar return estimate and is disabled by default; enter bars/year only for a suitable regularly spaced series. Simulation is not guaranteed returns.

## CSV format

```csv
time,open,high,low,close,volume
1704067200,100,103,99,102,1000
1704070800,102,105,101,104,1200
```

Use UTC Unix seconds or ISO 8601 timestamps with explicit timezone. All prices must be positive, volume nonnegative. No missing or duplicate timestamps. Import adjusted stock data where appropriate.

## Tests

```sh
pip install pytest httpx
python -m pytest -q
node --check static/app.js
```

External providers require network access; live responses, IBKR credentials, cloud access and sustained loads are not covered by automated tests. Do not enter trading secrets in the browser or commit them to GitHub.

## Next steps

1. Provider integration tests, persistent historical store, WebSockets, pagination/rate limiting, corporate actions and instrument metadata.
2. Full chart interaction, drawing tools, more indicators, proper Polymarket order/trade data and binary payoff simulator; manual paper trades.
3. Multi-asset/multi-timeframe strategies, position sizing, stop/limit simulation, optimization and walk-forward/out-of-sample validation.
4. Authentication, cloud synchronization, persistent jobs, sandboxed full Python strategy runner, audit logs, HTTPS deployment.
5. Revisit NautilusTrader, TA-Lib and Lightweight Charts integration after validating provider data and architecture. They are not included in this MVP.

## API docs

- https://docs.kraken.com/api/docs/rest-api/get-ohlc-data/
- https://docs.polymarket.com/
- https://www.interactivebrokers.com/campus/ibkr-api-page/webapi-doc/

## v0.6 workspace
Grouped timeframe buttons; keyboard-aware result list; up to four independent chart windows, optional floating layout with drag/resize. Polymarket history retries with explicit time bounds, falls back to actual trades for the matching outcome, and shows quotes separately when history is sparse. No synthetic price history. Public read-only restrictions remain. External APIs may be unavailable or rate-limited.

## v0.6.1
Polymarket price history and trade fallback use the current Data API v2 (token_id, bucket_seconds and cursor). Lower indicators support horizontal-only panning, centered Y zoom, draggable height, date and value readout. A one-time public feed check logs real Kraken and Polymarket results at service startup.

## v0.6.2
Polymarket candles aggregate recent actual executions from the v2 trade feed (up to 500 records per condition; first/last candle may be partial, missing intervals not filled, volume unavailable). Quote polling every five seconds when visible; separate price line, no midpoint fabricated into OHLC. If trade history is unavailable, the sampled line remains available. Lower indicator free X/Y panning restored. No default market on an empty workspace; explicitly chosen markets are restored locally.

## v0.7
Automatically selects highest reported 24-hour volume contract on Polymarket (Yes where available) and highest comparable USD-equivalent 24h spot turnover on Kraken when switching sources. Polymarket cursor history progressively loads up to 50 pages / 25,000 retained trades, with up to 5,000 displayed bars. Cache is in memory and evicts old markets, with no paid persistence. Kraken spot REST history is still limited to 720 native bars; IBKR remains disconnected. User-selected market is restored on reload.

Polymarket charts use actual timestamps for horizontal spacing, show blank intervals without trades, and retain neutral doji marks when open=close. Latest quote is marked on price axis. OHLC remains based on executed trades; the midpoint is not inserted into a candle.

## v0.8
TradingView Lightweight Charts 5.3.0 (Apache-2.0, attribution retained, package served from the Docker image) is the default renderer. Classic canvas remains available. Candles, Heikin Ashi (derived OHLC, not executed prices), Line and Area available; sampled history permits only Line/Area. Current price/history and all formula indicator values refresh together on the visible page, without intentional reset of zoom. Data status and indicator calculation status are shown separately. No fake trades or volume. Whitespace points preserve bounded gaps; very large gaps may be compressed. Existing custom indicators and floating workspace are retained.

## v0.8.1
Classic canvas only; removed TradingView dependency and renderer selector. Last is an optional, removable live price-line indicator (enabled once for existing workspaces). Added searchable grouped built-in indicators; volume-dependent presets unavailable for Polymarket until actual volume is supported. All existing chart types and formula editing remain. ADX uses exponential Wilder-style smoothing; VWAP resets at UTC day boundaries and uses typical candle prices, not tick executions.

Docker build runs a deterministic smoke check of every formula-based preset before publishing the image.

## v0.8.2
No automatic volume-ranked market selection in the UI. First visit to any source is empty until a market is selected. Last explicitly selected instrument and timeframe are stored separately per source, per chart window and browser; reopening a source restores its own choice. The prior single saved selection is migrated where available. Volume-ranking endpoints remain available but are no longer called by the interface.

## v0.8.3
Indicator availability is computed for actual selected market data and timeframe. Formula groups must produce at least two finite values, including the latest. Volume-dependent formulas require real volume; sampled observations cannot supply OHLC-range formulas; VWAP is intraday only. Unavailable presets and active overlays/panes are hidden without deleting saved choices. Custom formulas can reference earlier series in their own group or other active and available indicators; up to four dependency resolution passes. Availability is recomputed on data refresh. Maximum 64 scanned formula groups and 128 series per request for free-host resource protection.

## v0.8.4 — permanent data policy for Kraken and Polymarket
Both adapters use all verified public data available within the free hosting limits; indicator availability depends on actual data, not provider labels. Polymarket aggregates price, size, and taker side for each selected outcome. `volume` is shares, `turnover` is USDC, `delta` is signed taker shares. Each fill is requested once (taker_only=true); default provider dust filter remains. Missing sizes disable volume-derived indicators rather than inventing volume. Kraken volume is base asset and turnover is quote asset, calculated from exchange VWAP × volume. Intraday VWAP uses actual turnover where available; CVD is shown only when signed trade data is available. The retained trade history is bounded and first/last bars may be partial; no claim of complete all-time history. Volume Profile and Kraken signed-trade history remain future work.

## v0.8.5
First visit to an unused source selects its highest comparable 24-hour turnover market; subsequent visits restore the last selected instrument and interval. Kraken search results include a cached exchange last-trade price in the pair quote currency (5-second cache), Polymarket results include the corresponding Gamma outcome-price snapshot (percent, not a guaranteed executable quote). Missing prices show a dash. Focusing search clears the prior query and cancels outstanding search/default requests, without clearing the selected chart. IBKR remains disconnected.

## v0.8.6
Empty/focused market search opens ranked 24h volume lists, including price and turnover. Kraken prices in search and the chart headline are USDC equivalents based on actual spot conversion rates; historical candles and formula inputs retain the selected pair's original quote currency (explicitly labeled), avoiding retroactive conversion at today's rate. Native USDC pairs use their actual quote directly. No assumed peg or fabricated rates; missing conversion shows a dash. Polymarket popular search ranks contracts, shows both outcomes with shared contract turnover. Chart type order: Candles, Heikin Ashi, Line, Area. Per-source remembered choices remain unchanged.

## v0.8.7
Kraken and IBKR numeric displays use a narrow no-break space (U+202F) for thousands and a decimal comma. Prices use two fractional digits at or above one unit and adapt precision for sub-unit assets (up to 14 fractional digits). Search prices, chart headline, axis and cursor labels, turnover and indicator readouts use consistent locale formatting. Polymarket retains existing English-style percentage/number formatting. Raw data and calculations are unchanged.

## v0.8.8
Kraken popular list and initial default rank only actual spot pairs quoted directly in USDC, by descending actual 24-hour USDC turnover. Search prioritizes native USDC pairs and sorts them by turnover, while retaining other matching quote currencies for explicit selection. Previously remembered instruments are not overwritten. Polymarket and IBKR behavior unchanged.

## v0.8.9
Minimal branding: MarketLab plus version in the header, no footer. A native SVG favicon and generated PNG launcher icons (192/512) with web manifest support adding MarketLab to the home screen and standalone launch. No service worker or offline data cache; live market data still requires a network connection. Browser installation UX depends on browser/platform. Icons generated during Docker build with Python standard library only.

## v0.9.0
Each chart window has separate source profiles (Kraken, Polymarket, IBKR). Indicator selection/order, custom and edited definitions, colors, pane heights, preferred chart type, floating/docked layout, extra chart windows and positions are isolated per source. Last market/timeframe memory remains separate. Chart zoom and manual Y scales for price and indicator panes are additionally remembered by instrument and timeframe (up to 100 per source/window); latest-follow mode and historical time anchor are restored. Existing shared settings migrate once to the last open source, other sources start independently. Watchlist remains shared. Data availability is recomputed on each source, without deleting saved choices. Settings stay in local browser storage.

## v0.9.1
Select any available indicator to add it immediately; the chooser resets and excludes already-active items, and removing one makes it selectable again. Removed the built-in Last price line, axis badge, midpoint marker and automatic insertion in all source profiles. Existing saved Last selections and overrides are ignored and cleaned on load. The normal market price headline and genuine historical candle/line data remain. Custom indicators and independent source settings are preserved.

## v0.9.2
Persistent drawings per source/window/instrument/timeframe, separate for replay and live: trend, horizontal, vertical, rectangle, freehand, color, undo and clear. Replay uses a frozen snapshot of currently available history, excludes the latest potentially incomplete candle, selects a UTC date, shows only the historical prefix before that date, then reveals one bar per step; indicators calculate on the revealed prefix only. Play/pause, step backward/forward, speeds and return to live. Live polling is suspended in replay. Historical replay is manual strategy practice, not automatic backtesting; future bars are withheld in the UI/calculation input, not a server-side security boundary. Existing browser-local profiles persist across normal closing/reopening. No cross-device synchronization or guarantee against clearing browser storage.

Portable settings backup/restore exports JSON for the MarketLab local storage namespaces, including profiles and drawings, without credentials or raw market history. Restore replaces matching keys after confirmation and reloads the app. No account or paid persistence service required.

## v0.9.3
Mobile drawing uses unified Pointer Events (touch, pen, mouse), pointer capture, continuous time/price coordinates, ignores additional pointers while drawing, supports coalesced pen events and commits the final touch position. Pan mode retains two-finger pinch. Auto refresh and replay advancement defer while drawing; touch targets are at least 44px on coarse pointers. Drawings remain browser-local.

## v0.9.4
Clear drawings immediately removes drawings for the current instrument, timeframe and live/replay mode, without a confirmation dialog.

## v0.9.5
The indicator catalog contains a single default period per built-in type: EMA 9, SMA 20, and all other unique types. Legacy EMA 20/50/200 and SMA 50/200 definitions remain only for already-selected indicators and their formulas, preserving existing profiles. Periods can still be changed in the indicator editor, and additional variants can be created as custom indicators. Availability filtering remains enabled for all sources.

## v0.9.6
Order Flow strategy workspace: signed taker flow over a configurable window, normalized CVD change, top-N order book imbalance, spread and liquidity filters, rank by minimum absolute aligned CVD/OBI strength. Scan up to 12 high-volume active Polymarket contracts and both outcomes. Missing, stale, truncated or invalid data are excluded. Public read-only APIs only; no real orders. Scan/record snapshots in browser for later long-only paper testing with next observed ask/bid, depth and gap checks, configurable fees. Historical order book data is not backfilled from OHLCV; test results require recorded snapshots. User settings and samples are local; scan is bounded to protect free hosting.

## v0.9.7
Simplified strategy workspace: only Use strategy is visible, with four editable parameters (15-minute CVD window, ±20% normalized CVD threshold, five price levels per side, ±30% OBI threshold). New preference namespace resets these defaults once; subsequent edits persist. Both signals must meet thresholds with the same sign, inclusive. Spread/depth/trade-count are informational, not extra numerical filters; invalid/stale/missing data remain excluded. Testing and manual recording controls are hidden for now; existing samples and implementation retained.

## v0.9.8
Removed manual Refresh and Replay controls and replay runtime. Automatic market refresh remains enabled. Chart header controls appear on their own row above drawing tools; axis zoom controls below the chart are retained. The workspace is permanently docked in the fixed Market, Chart, Watchlist, Indicators order, with optional additional chart windows appended. No panel dragging, floating layout or reset-layout buttons. Old floating preferences are ignored; live drawings, indicators, per-source settings and previously stored replay drawings remain in storage. Replay drawings are no longer displayed. Strategy scanning unchanged.

## v0.9.9
The strategy scanner covers all active Polymarket contracts meeting $10,000 in 24-hour volume, with no expiry-date filter or top-12 cap. Cursor pagination by descending daily volume, 40 contracts per page; batched order books before CVD, 8 workers for candidate conditions. Partial results and unavailable data counts are explicit; page errors stop the scan rather than claim completion. Volume threshold is fixed, strategy's four editable settings unchanged. Data sampled during the scan, not one simultaneous snapshot. Existing hidden single-market recording remains.

## v0.9.10
Order Flow results sort by scheduled market end time ascending, unknown dates last; ties by signal strength then spread. Scheduled end dates are displayed, date-only values are labelled. The $10,000 volume screen remains unchanged and expiry is not a filter. Use strategy switches to Stop search while scanning; aborts the browser request, prevents fetching further pages, retains completed-page results and saves their snapshots. A server batch already executing may finish, but its results are not appended after stopping.

## v0.9.11
Use strategy activates two additional live chart panes on Polymarket: normalized CVD over the configured trade window (raw share delta in readout) and OBI over the configured book levels. Both display the actual configured positive/negative thresholds, last-hour timestamped observations, independent data errors and source-specific current outcome. A scan result seeds the panes immediately when opened, then the selected outcome is sampled every 30 seconds while visible; no extra per-market polling during a running scan. No invented historical order books; missing periods are not interpolated across gaps >90 seconds. Existing indicators are untouched. Strategy activation persists per chart window; close the panes using ×. Observations remain browser-local.

## v0.9.12
The full $10,000-volume scan still examines all eligible active markets, but shows at most ten matches, earliest scheduled end first. Each result has an independent close button; dismissed outcomes cannot reappear during the same scan. After the scan ends or is stopped, displayed outcomes receive a batched live refresh every 30 seconds while the page is visible. Nonmatching or unavailable results are explicitly marked and remain until closed; closing the last card stops monitoring. A new search resets dismissals and finds new matches. No recurring full-market scan is started automatically. CVD and OBI panes can also be closed individually. Existing chart data and strategy parameters are unchanged.

## v0.9.13
Remove the close buttons from individual strategy result cards; keep the ten-result cap and scheduled expiry order. Result and selected-chart Order Flow polling target a five-second start-to-start interval, with no overlapping requests within either polling loop, and a four-second server cache for live snapshots. When the selected chart uses the same monitored outcome and parameters, reuse its watch observations instead of redundant requests. Actual updates can take longer if upstream responses are slow; no fake data. Existing close controls for chart windows and individual indicator panes are retained.

## v0.9.14
Search eligible active contracts by descending 24h volume, stop requesting new pages when 30 matching outcomes have been collected (or the list ends), and display the selected cohort in scheduled expiry order. Monitor only that cohort every five seconds when visible. Remove an outcome when fresh verified CVD or OBI fails its threshold, their signs disagree, or a complete window has zero trades. Temporary missing data is marked unavailable, not interpreted as a failed signal. Do not automatically refill removed results; Use strategy starts a new scan. Watch API supports up to 30 outcomes with bounded concurrency. Actual refresh time depends on upstream response time.

## v0.9.15
Display an external Polymarket event link immediately below the price in the chart header. Use Gamma event slugs carried through popular/search/strategy results and saved market selections; resolve older saved markets by verified token metadata. Hide the link when the source is different or no verified event slug exists. The link opens the original event in a separate tab; a multi-market event may require choosing its specific submarket there.

Build fix for v0.9.15: restore the existing ranking cache to polymarket_ranked, not the dict-accepting event URL helper. Preserve the existing market scan tests and add a cache placement regression check.

## v0.9.16
Keep the selected cohort of up to 30 matches under continuous live monitoring after the initial search. Fix the watch and chart snapshot cache timestamp to use collection start time, so slow collection cannot cause the next cycle to reuse an already-old snapshot. Add an independent five-second recovery timer, 45-second client request timeout, rate-limit retry handling, and a visible last successful check timestamp and cycle count. No automatic replenishment; confirmed failed signals are removed as before. Polling remains visible-tab only and does not overlap within a client loop.

## v0.9.17
Remove the volume threshold and the 30-result display/search cap. Use Gamma keyset pagination with a fixed scan-start anchor and a 72-hour end-date window, ascending endDate; validate each returned market locally. Keep all verified matches sorted by scheduled end. Monitor in successive batches of up to 30 outcomes, removing confirmed failures and expired markets. The five-second interval is a target for small lists; large lists necessarily take longer for a complete refresh. New searches remain manual, Stop search retains received results. Date is the provider's scheduled end, not a guaranteed closing or resolution time.

## v0.9.18
Remove the Match score from strategy results and tie-breaking. Keep an immutable discovery snapshot per outcome; subsequent search pages append only previously unseen matches, ordered by scheduled end. Do not refresh, remove or revalidate existing result cards; the next page starts at a five-second target cadence with no overlapping requests, ending when the cursor is exhausted or Stop search is pressed. A new search resets the list. Price next to the result title is the verified bid/ask midpoint at discovery, with timestamp and both bid/ask prices shown. Selected chart and its CVD/OBI panes retain independent live updates. The 72-hour expiry filter and unlimited results remain.

## v0.9.19
Display the original Polymarket Gamma outcomePrices value for the exact Yes/No outcome, rather than a locally calculated midpoint. The value is captured during discovery and remains unchanged until a new scan. Missing values are displayed as unavailable; bid and ask remain separately visible. The Gamma snapshot can differ from the live website as prices change.

## v0.9.20
Polymarket charts keep the actual executed-trade OHLCV rows unchanged, but render an explicitly marked current quote preview at the server's current interval bucket while following the latest data. Its close equals the current midpoint shown in the header, even when trade history is delayed; high/low reflect observed quote samples and any real trades in the same bucket. A hollow/dashed candle or dot distinguishes this visual-only preview from executed-trade history. In Heikin Ashi mode historical candles remain derived, the current preview is deliberately unsmoothed. When a new interval begins the old preview is discarded rather than saved as a historical trade candle. Formula indicators and volume continue to use only verified source rows. Manual historical scrolling is unchanged.

## v0.9.21
Restore a minimum 24-hour trading volume of $10,000 using Gamma volume24hr (not lifetime volume). Include the exact boundary, exclude missing or lower volume before requesting order books or trades, and retain the 72-hour expiry filter, ascending expiry sort, unlimited immutable discovery results, and five-second next-page cadence. No early pagination stop on low-volume markets because the pages are ordered by expiry.


### v0.9.24
Removed the dedicated Polymarket strategy scanner, its configuration and live strategy panes, and its API routes. General market search, charts, formula indicators and watchlists remain unchanged. Earlier strategy entries are historical release notes.


### v0.9.50
Polymarket Search (or Enter) uses two explicit modes: blank Find an event scans the general market universe with the configured filters and verified upstream sorting; nonblank text queries Gamma public-search directly and matches all case-insensitive terms only against the event title. Name search retains upstream relevance order, paginates results, ignores general filters/sort (including the 48-hour horizon), and opens all currently tradeable positions in the selected event. Changing text does not start a search until submitted. Kraken and IBKR labels and behavior are unchanged.


### v0.9.51
Polymarket Sort offers End, Volume 24h and Liquidity (Volume/Liquidity remain verified native Gamma ordering). End explicitly scans open event pages using live=true and then start_time_min; local validation excludes ended/unknown events, groups by event ID and ranks across both streams by expected finish in either direction. Event start uses startTime or a consistent gameStartTime, never market opening startDate. Recognized sports use coarse typical wall-clock duration with a rolling 15-minute floor for overrunning live matches, marked Estimated end; other events use their own future endDate. Events without usable status or end are excluded. Existing filter settings persist; in End mode the End horizon applies to the same event finish used for ranking, other filters still match underlying tradeable positions. Results are provisional until both streams are exhausted. Explicit name search and other providers unchanged.


### v0.9.52
MarketLab groups main and More Markets events with the same exact Polymarket slug stem into one discovery card across pages and sort modes. Match counts deduplicate outcome tokens; opening a card also looks up its exact sibling slug and combines available positions while retaining existing filters, individual market links and condition IDs. Missing siblings (404) are normal; failed lookups are shown as partial. No fuzzy title merge, and distinct dated matches remain distinct.


### v0.9.53
Keep the three previously verified Polymarket sort choices visible across builds even when a fresh sample has tied values and is inconclusive. Native Volume/Liquidity requests still reject API fallback and inconsistent ordering at runtime. More Markets grouping and saved filters remain unchanged.


### v0.9.54
End scans three independent open-event streams: explicit live, future startTime, and future endDate. The last covers pending predictions in every category, including events with no live stage and no scheduled start. Non-game open events with a future deadline are internally classified Upcoming (pending outcome); completed or expired events and games with unknown current status are excluded. Existing market filters and cross-stream event grouping remain unchanged. Sports futures without game timing use their published deadline, not a fabricated match duration.


### v0.9.55
Discovery cards and matching contracts display Category alongside volume, spread and end. Source categories and recognized Polymarket tags use the same aliases as the category filter; multiple recognized categories are shown together, other explicit categories are retained, and unavailable classification is Unknown. Named event results display category even without market metrics. Search and filter behavior is unchanged.


### v0.9.56
Revert experimental lifecycle-based End sorting completely. End again uses original native Gamma /markets/keyset order=endDate and original contract end-date filters, both directions, without start-time/live streams, estimated durations or event status labels. Category display, exact More Markets grouping and the three sort choices remain unchanged. The earlier v0.9.51 and v0.9.54 experimental End behavior is superseded.


### v0.9.57
Native market discovery often omits full event tags. Display-only category enrichment fetches official event/market tags for unknown result cards, with bounded parallel requests and a ten-minute cache. Recognizes Weather and other categories outside the filter menu, and falls back to actual topic tags rather than inventing a classification. Native End ordering, result membership, filter thresholds and saved settings are unchanged. Unknown remains only when source classification is unavailable.
