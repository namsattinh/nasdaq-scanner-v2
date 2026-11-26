# Android design specification (NASDAQ Scanner)

**Brand**
- Name: NASDAQ Scanner. Tagline: Intelligent Market Analysis. Author: Johnny_Vu.
- Logo: a scanning lens over rising volume bars (original artwork). The same mark is used for the adaptive icon (`ic_launcher_foreground.xml`), the splash screen and `BrandLogo()`.

**Palette** (`ui/Theme.kt`)
- Dark theme by default. Navy `#0B1A33`; background `#0B1220`; surfaces `#111A2B` / `#18233A`.
- Up = blue (`#60A5FA` dark / `#1D4ED8` light). Down = red (`#F87171` / `#B91C1C`). Neutral = grey.
- Direction is never shown by colour alone: ▲ ▼ ■ and signs are always present.

**Typography**: the system sans font with tabular figures (`tnum`), so numbers line up. Sizes come from `AppTypography`.

**Navigation**
- Bottom bar: Dashboard, Scanner (Daily / Intraday), Watchlist, Alerts, Settings.
- Secondary screens: stock details, signal analytics, about, release notes.
- Scroll states and filters live in the ViewModel, so they survive tab switches and refreshes.

**States**: skeleton loaders on first load; empty, offline and error states with Retry. Old data stays visible while refreshing.

**Smart Value Flash** (`core/Live.kt` FlashTracker + `FlashText`)
- Keyed by symbol + metric, with a default duration of 600 ms and a fade.
- No flash on: the first load, sort/filter, tab switches, unchanged values, or null transitions.
- Turned off by the setting, by "reduce motion", or when the phone's animations are off.

**Auto refresh** (`RefreshPolicy`)
- 30 s by default, 15 s minimum.
- Exponential backoff up to 5 minutes; at most one request in flight per section; ETag/304 reuse.
- Only the visible screen plus `/api/market` is refreshed. Foreground only. A countdown is shown in the status bar.

**Labels**: "SIP Delayed — NOT Realtime" is always visible. Four distinct times are shown: market-data time, scanner computation, app fetch and last successful refresh.
