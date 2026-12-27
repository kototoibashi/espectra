---
title: Usage
---

# Usage

[日本語](jp/usage.md) · [Documentation index](index.md)

This is the user guide for the PC program, `ismviz`: what the screens show, how
automatic recording works, which options exist, and what to do when something
goes wrong. To put the firmware on the board first, see
[Firmware](https://github.com/kototoibashi/espectra/blob/master/firmware/README.md).

The web UI is **Japanese only** (and calls itself "ISM Band Monitor"). This page
quotes each label in Japanese with its meaning; the buttons and controls are
listed under [Button labels](#button-labels).

## Words used on this page

| Word | Meaning |
|---|---|
| band | A range of frequencies handled as one screen, such as 2.4 GHz (2400–2483.5 MHz) |
| snapshot | One very short reception. The program takes many of them |
| occupancy | For each narrow slice of frequency, the share of snapshots in which a signal was present |
| channel utilization | The same kind of share, per channel (a Wi-Fi channel, a cordless phone carrier, or a fixed block of a mobile band) |
| noise floor | The level measured when nothing is transmitting |
| threshold | Noise floor plus a margin (8 dB by default). A level above it counts as "signal present" |
| waterfall | A picture of strength over time: frequency across, time down |
| gain | How much the receiver amplifies. It is a step number of the chip, not a value in dB |
| automatic patrol | Cycling through bands one after another and recording each |
| control (指揮権) | The right to change the band, gain and other receiver settings |
| Logger | The part of the program that runs the patrol and records. It holds control at startup |

## Placing the board, and the PC's radios

Anything transmitting nearby shows up strongly and hides the surrounding signals
you want to observe. We recommend setting up the following before you start.

- Keep transmitters (phones, Wi-Fi routers, USB 3.0 devices and cables and so on)
  as far from the board as you can. A USB extension cable lets you move the board
  away from the PC.
- **Turn Bluetooth off on the PC that reads the data over USB** (it uses
  2.4 GHz), and do not use Bluetooth mice or keyboards.
- For that PC's WLAN (Wi-Fi) and WWAN (built-in mobile data modem), do one of the
  following:
  - Turn both off.
  - Use airplane mode (check that Bluetooth did not stay on).
  - If it needs Wi-Fi, lock it to 5 GHz. The original ESP32 cannot receive 5 GHz,
    so that traffic stays out of the observation (use wired Ethernet if you later
    observe 5 GHz). Keep WWAN off in this case too: its transmissions show up
    directly in the mobile uplink bands.

With the PC's Wi-Fi off, you need wired Ethernet to open the web page from
another device. The [Wi-Fi traffic correlation](measurements.md#wi-fi-traffic-correlation)
measurement, in contrast, does use the PC's Wi-Fi.

## Starting the program

Run it from the folder of the repository. All default file paths are relative to
the folder you run it in.

```sh
python -m ismviz --port COM3            # Windows example
python -m ismviz --port /dev/ttyUSB0    # Linux example
python -m ismviz --sim --rr-dwell 0     # no board: simulated signals, no patrol
```

Either `--port` or `--sim` is required. Then open <http://127.0.0.1:8765/>.

The simulator has signals only at 2.4 GHz and 5 GHz (add `--band 5g` to see the
latter). With the patrol running, most bands would show nothing but noise.

## What you see at startup

The terminal prints where it records and the address of the web page:

```text
Recording 1-minute aggregates to ismviz-history.db (retention 400 days)
Recording waterfall rows to data/waterfall (lossless, rolling 15 days, lossy retention 400 days)
Static history export to history (daily JSON.gz, refreshed every 10 minutes)
ISM band monitor: http://127.0.0.1:8765/  (Ctrl+C to stop)
```

The automatic patrol starts at once, so the page changes by itself:

| Time after start | What happens |
|---|---|
| First 60 s | 2.4 GHz |
| Next 5.3 minutes or so | **Wideband scan**: a sweep over 900–3600 MHz. 「サーベイ中: …」 (scan in progress) appears, the frequency axis keeps moving and much of it is only noise. The band selector still shows the previous band. This is normal |
| After that | The remaining bands, 60 s each, then back to 2.4 GHz. One round of the 10 bands takes 10 minutes; the wideband scan is repeated about once an hour |

## Automatic patrol and manual control

The ESP32 can only receive part of the radio spectrum at a time. To record many
bands with one board, the program listens to one band for a while, moves to the
next, and repeats. That is the **automatic patrol**. The program part doing it is
called the **Logger**.

If you want to watch one band, you take **control** from the Logger. The patrol
pauses until you give control back.

The line next to the band selector tells you who has control:

| Text on screen | Meaning |
|---|---|
| 「指揮権: Logger (全帯域を巡回記録中、次は X あとN秒)」 | The patrol is running; band X follows in N seconds |
| 「指揮権: あなた (無操作10分でLoggerへ返還)」 | You have control; it returns after 10 minutes without operation |
| 「指揮権: 〈name〉 (操作すると取得を確認します)」 | Someone else has control; operating a control asks before taking over |
| 「指揮権: なし」 | The patrol is off (`--rr-dwell 0`) |

### Taking control

- Press 「指揮権を取る」 (take control), **or**
- simply change 「帯域」 (band), 「しきい値」 (threshold), 「集計窓」 (statistics window),
  「ゲイン」 (gain) or 「AGC」, or press 「統計リセット」 (reset statistics).

Taking control from the Logger needs no confirmation. Taking it from another
person shows a confirmation dialog first.

### While you have control

- The patrol stops. **Other bands are not recorded** and no wideband scan runs (a
  scan in progress is aborted).
- The band you hold is still recorded.
- The gain stays fixed. Right after 「指揮権を取る」 it is whatever the patrol was
  using at that moment; choosing a band applies that band's default gain.
- Other viewers keep watching the same live screen.
- If you take control with 「指揮権を取る」 during a wideband scan, the screen stays
  on the 17 MHz slice being scanned. Choose a band in 「帯域」.

### When control returns to the Logger

- You press 「Loggerへ返還」 (return to Logger).
- You do not operate the page for 10 minutes. A warning appears about 1 minute
  before. Clicks, key presses and scrolling on the main page extend the time.
- You reload or close the main page, or move to another page. Changing
  「ゲイン表示補正」 or 「ゲイン合成表示」 also does this (see [Known issues](#known-issues)).

To turn the patrol off altogether, start with `--rr-dwell 0`. Then anyone who can
open the page can change settings without confirmation, and the all-bands page
shows no panels.

## Main page (`/`)

![Main page: spectrum, occupancy and waterfall of the 2.4 GHz band](images/ui-main.png)

### Header

The badge shows the chip name (or 「実機」, real device), or 「シミュレーション信号」
(simulated signals). The status line next to it reads:

| Item | Meaning |
|---|---|
| 「N sweep/s」 | How many times a second the whole band is covered. A wide band is received in several tuning steps; one pass over all of them is a sweep |
| 「実観測時間 N%」 | Share of the time the receiver was actually listening |
| 「観測数 N」 | Number of snapshots behind the current statistics |
| 「再試行 N」 | Failed receptions that were retried |
| 「⚠ クリップ N%」 | The signal is too strong for the current gain; lower it. Only detected with `--mode cap` |

Errors such as a serial port that cannot be opened appear here, after a ⚠ sign.

### Controls

| Label | What it does |
|---|---|
| 「帯域」 | Band to receive (12 choices) |
| 「指揮権を取る」 / 「Loggerへ返還」 | Take control / return it to the Logger |
| 「マーカー設定」 | [Frequency markers](#frequency-markers) |
| 「全帯域ウォーターフォール」 / 「連続記録」 | Open the all-bands page / history page |
| 「表示設定」 | [Save or share display settings](#saving-and-sharing-settings) |
| 「しきい値 ノイズフロア+N dB」 | Margin above the noise floor, 3–30 dB (default 8) |
| 「集計窓」 | Time span of the statistics: 5 s, 30 s (default), 2 min, 10 min |
| 「ゲイン」 and 「AGC」 | Gain slider; AGC lets the chip adjust the gain automatically |
| 「ゲイン表示補正」 / 「ゲイン合成表示」 | [Gain correction](#gain-correction-on-screen) (both on by default) |
| 「一時停止」 / 「再開」 | Freeze / resume the picture in this browser only; recording continues |
| 「統計リセット」 | Clear the live statistics (recorded data is kept) |
| 「CSV」 | Download the current spectrum as `ism_occupancy.csv` (columns `freq_mhz,occupancy,avg_db,max_db,floor_db`) |

### Charts

| Chart | Contents |
|---|---|
| 「スペクトラム (dBFS, 未校正)」 | Strength per frequency. 「直近」 latest, 「平均」 average, 「最大保持」 peak (held 60 s, then falls 1 dB per second), 「しきい値」 threshold. dBFS is a level relative to the largest value the receiver can represent; it is uncalibrated, not an absolute power |
| 「周波数ごとの占有率 (%)」 | Occupancy per frequency. Bars are orange when rising (「上昇」) and blue when falling (「下降」) compared with 5 seconds earlier, grey when flat (「横ばい」) |
| 「ウォーターフォール (上が新しい)」 | Strength over time, newest row at the top |

Move the mouse over a chart to read the values at that frequency.

A waterfall holds 220 rows. Its vertical axis counts rows, not equal time steps.
When the page opens it is filled from the recording (up to the last 15 minutes of
the current band), and live rows then push the old ones out.

## All-bands page (`/wall.html`)

![All-bands page with the waterfalls of the 10 patrolled bands](images/ui-wall.jpg)

「全帯域ウォーターフォール (巡回)」 shows one panel for each band in the patrol.
Only the band being received moves; the others stay as they were when last
visited. On opening, the panels are filled from the last 60 minutes of recording,
one band after another. A white horizontal line marks a gap in observation.

| Panel status | Meaning |
|---|---|
| 「● 観測中」 | Being received now |
| 「最終 HH:MM:SS (N秒前 / N分前)」 | Last observed at that time (N seconds / minutes ago) |
| 「未観測」, 「巡回待ち」 | Not observed yet; waiting for the patrol |
| 「凍結 (最終観測)」 | Spectrum or occupancy view showing the last observation |

**Clicking a panel** switches between waterfall, spectrum and occupancy. It goes
back to the waterfall 30 seconds after the last click.

| Control | What it does |
|---|---|
| 「← メイン」 | Back to the main page |
| 「表示」, 「パレット」, 「表示設定」 | Colouring mode, colours, saved settings (shared with the main page) |
| 「↑」 「↓」 | Move the panel earlier / later |
| 「サイズ」 | Normal, two columns wide, full width |
| 「範囲」 | Display range for this band only |
| 「非表示」, 「〈band〉 を戻す」 | Hide the panel / bring it back |
| 「メインへ」 | Open this band on the main page (the patrol resumes; see [Known issues](#known-issues)) |

Panel buttons appear when the pointer is over a panel (always on touch devices).
The explanatory text at the top can be closed with ×; 「表示設定」 →
「説明文を再表示」 brings it back.

## History page (`/history.html`)

![History page: utilization over 24 hours and by time of day](images/ui-history.jpg)

「連続記録」 (continuous recording) reads the per-minute utilization the program
has saved. It covers the 10 patrolled bands.

| Control | Choices |
|---|---|
| 「帯域」 | Band |
| 「ゲイン」 | 「preset (N) + 旧記録」: records at the band's default gain N, plus records without a gain number (for example AGC). 「全gain集計」: all gains together. 「gain N」: one gain |
| 「期間」 | 6 hours, 24 hours (default), 7 days, 30 days; one point per 1 min, 5 min, 30 min, 2 h |
| 「記録CSV」 | Download the selected series as `ism_history.csv` |

- Upper chart: utilization over time. The thick line is the highest of all
  channels, thin lines are single channels. Gaps in the line are times without
  records.
- Lower chart 「時刻帯ごとの混み具合 (直近14日の平均)」: average of the last 14 days
  by hour of day (your browser's local time), to see when a band gets busy.

The page reloads its data every 60 seconds, but the data itself is written out
every 10 minutes. Results of the wideband scan are not shown on any page.

## Display settings

### How the waterfall is coloured

Choose with 「表示」. The last two modes help to see **when something starts or
stops**: they compare each row with the one before (Δt means change over time).

| Choice | Colour shows | Brightness shows | A steady strong signal looks |
|---|---|---|---|
| 「振幅 (フロアからのdB)」 (strength, the default) | strength above the noise floor, using the palette | (part of the palette colours) | the colour at the strong end of the palette |
| 「色相=振幅 × 輝度=Δt微分」 | strength (blue weak to red strong) | change: bright when a signal appears, near black when it vanishes | dim |
| 「輝度=振幅 × 色相=Δt微分」 | change: red rising, blue falling, grey steady | strength | bright grey |

### Palettes

「パレット」 opens 「カラーパレット」, shared by the main and all-bands pages. It has
one tab per colouring mode.

| Tab | Presets | What you can edit |
|---|---|---|
| 「振幅モード」 | default, viridis, inferno, grey, rainbow, jet, turbo, magma, custom | Colour stops (position and colour); 「ストップ追加」 adds one, 「削除」 removes one |
| 「Δtモード (色相×輝度)」 | default (blue to red), 赤色立体地図風 (red relief map style), viridis, inferno, grey, turbo, jet, magma, high contrast, subtle, custom | Colour stops by strength, and the brightness curve: 「基準輝度」 base brightness, 「上昇ゲイン」 / 「下降ゲイン」 brightening / darkening on change, 「デッドバンド」 changes to ignore, 「飽和Δ」 change at which the effect is full |
| 「Δt色相モード (輝度×色相)」 | default, vivid, cyan/magenta, green/red, high contrast, subtle, custom | Colour stops by change (0% fastest fall, 50% steady, 100% fastest rise), and 「基準輝度」, 「輝度ゲイン」, 「デッドバンド」, 「飽和Δ」 |

The 「ゲイン」 in these slider names means strength of the effect, not receiver gain.

### Display range

The range says which strengths are spread over the palette, in dB above the noise
floor. The default is +2 to +32 dB; values outside take the end colours. Narrow
it to make weak signals stand out.

- For all bands: the sliders at the top of 「パレット」.
- For one band: 「範囲 (この帯域)」 on the main page or 「範囲」 on a panel.
  「Globalに戻す」 removes the override.

### Gain correction on screen

During the patrol the gain changes every second (see below). Without correction
the picture would flicker at that rhythm.

| Setting | Effect |
|---|---|
| Both on (default) | The **gain-composite display** (「ゲイン合成表示」) merges the readings of the different gains into one picture, aligned to the band's default gain |
| 「ゲイン合成表示」 off | Only the current gain, shifted to the level of the default gain |
| 「ゲイン表示補正」 off | Raw values |

Recorded data is not corrected. The waterfall rows filled in from the recording
when a page opens are always corrected and merged. For the rules, see
[How it works](algorithm.md#gain-composite-display).

### Frequency markers

Markers are labels drawn over the charts, such as Wi-Fi channels. Open
「マーカー設定」, tick the groups to show, and use ↑ ↓ to set which is drawn in
front.

| Group | On by default |
|---|---|
| 「Wi-Fi ch1/6/11」 | yes |
| 「BLE広告37/38/39」 (Bluetooth Low Energy advertising channels) | yes |
| 「DECTキャリア」 (cordless phone carriers) | yes |
| 「LTE割当 (事業者・方向)」 (mobile operator allocations and direction) | yes |
| 「衛星ダイレクト (NTN)」 (satellite direct-to-phone) | yes |
| 「Wi-Fi全チャネル」, 「BLE全チャネル」, 「DECT帯域」 (all Wi-Fi channels, all BLE channels, DECT band) | no |

The mobile allocations are **Japanese**: DCM = NTT Docomo, KDD = KDDI,
SBM = SoftBank, RKT = Rakuten Mobile, UQ = UQ Communications, WCP = Wireless City
Planning, BWA = regional broadband wireless access. ↓ is downlink (tower to
phone), ↑ is uplink (phone to tower), and no arrow means both on one frequency. A
label with two names (DCM/RKT) differs by region. The satellite groups are drawn
dashed at (MHz) KDD 1920–1925↑ / 2110–2115↓, DCM 1940–1945↑ / 2130–2135↓,
SBM 1975–1980↑ / 2165–2170↓.

Which groups are shown, and their order, are saved per browser. The **definitions
are shared by everyone**: edit them under 「定義JSONを編集 (全グループ)」 and press
「定義を保存」 (saved to `data/markers.json`; control is not needed). The text box
holds all groups, and saving replaces them all with its contents, so add to what is
there. The format is:

```json
{"groups": [{"name": "My markers", "enabled": true, "elements": [
  {"type": "bracket", "lo": 2400, "hi": 2420, "label": "example", "color": "#00a0e9"},
  {"type": "tick", "mhz": 2440, "label": "spur"}
]}]}
```

Element types are `channels` (`band`, `select`: a list of numbers or `"all"`),
`bracket` (`lo`, `hi`, optional `"dash": true`), `tick` (`mhz`) and `ticks`
(`items`). `color` is `#rrggbb`, `s1`, `s2`, `s3` or `ink2`. Limits: 1–32 groups,
unique names up to 40 characters, labels up to 24, up to 200 elements per group.

### Saving and sharing settings

Panel layout, palettes, display ranges, marker selection, colouring mode, gain
correction switches and hidden explanations are saved **in the browser** (local
storage), not on the server. 「表示設定」 moves them to another browser:

| Button | What it does |
|---|---|
| 「JSONをコピー」 / 「JSONをダウンロード」 | Export as text / file |
| 「上のJSONを適用」 / 「ファイルから適用」 | Import from the text box / a file |
| 「共有URLをコピー」 | Make a URL (`?cfg=…`) that carries the settings. Opening it on the main or all-bands page applies and saves them |
| 「デフォルトに戻す」 | Restore the defaults |

Marker definitions are not included. A shared URL sends the settings to the
server as part of the address; the server does not store them.

## Patrol settings file

To change which bands are visited, for how long and at which gain, create
`data/patrol.json` (or point `--patrol-file` elsewhere). Without the file, the
built-in patrol below is used.

```json
{"sequence": [
  {"band": "2g4", "gains": [10, 20, 30], "dwell": 60, "interleave": 1.0},
  {"band": "dect", "gain": 25},
  {"scan": [900, 3600], "dwell_per_segment": 2, "every_minutes": 60, "gain": 40}
]}
```

### Band entries

| Key | Meaning | Allowed |
|---|---|---|
| `band` | Band name (table below) | required |
| `gains` or `gain` | List of gains, or a single one | required; 1–16 integers, each 0–81 |
| `dwell` | **Seconds** spent on the band per visit | 10–3600; default `--rr-dwell` |
| `interleave` | Switch to the next gain of the list every this many seconds during a visit (**gain interleaving**). Without it, each visit uses the next gain of the list | 0.2–3600 |

`dwell` here is a time. The command-line option `--dwell` is something else: the
number of back-to-back captures merged into one snapshot.

With interleaving, each gain keeps its own statistics and is recorded separately;
the first 0.5 s after a switch is left out of the utilization records.

### Band names and the built-in patrol

LTE is the 4G mobile phone system, and B1, B3 and so on are its band numbers.
The built-in patrol visits 10 bands for `--rr-dwell` seconds (60) each, switching
every 1 s between the default gain and 10 steps below and above it (limited to
5–55). "Downlink" is tower to phone, "uplink" phone to tower.

| `band` | Name on screen | MHz | Default gain | Gains in the built-in patrol |
|---|---|---|---|---|
| `2g4` | Wi-Fi 2.4GHz | 2400–2483.5 | 20 | 10, 20, 30 |
| `dect` | DECT 1.9GHz (cordless phones) | 1893.65–1906.35 | 25 | 15, 25, 35 |
| `lte_b41` | LTE B41 2.5GHz | 2496–2690 | 40 | 30, 40, 50 |
| `lte_b1` | LTE B1 DL 2.1GHz (downlink) | 2110–2170 | 35 | 25, 35, 45 |
| `lte_b1_ul` | LTE B1 UL 1.95GHz (uplink) | 1920–1980 | 40 | 30, 40, 50 |
| `lte_b3` | LTE B3 DL 1.8GHz (downlink) | 1805–1880 | 35 | 25, 35, 45 |
| `lte_b3_ul` | LTE B3 UL 1.75GHz (uplink) | 1710–1785 | 40 | 30, 40, 50 |
| `lte_b8` | LTE B8 DL 900MHz (downlink) | 925–960 | 50 | 40, 50, 55 |
| `lte_b8_ul` | LTE B8 UL 900MHz (uplink) | 880–915 | 50 | 40, 50, 55 |
| `lte_b42` | LTE B42 3.5GHz | 3400–3600 | 50 | 40, 50, 55 |
| `lte_b40` | LTE B40 2.3GHz | 2300–2400 | 40 | not patrolled (in Japan only 2330–2370 MHz is assigned to mobile phones) |
| `5g` | Wi-Fi 5GHz | 5170–5835 | 20 | not patrolled; the original ESP32 cannot receive it |

Being in this list does not mean a band can be received: see
[What can be received](measurements.md). To drop bands that give nothing on your
board (B8 and B42 did not on the board tested), list only the ones you want.

[`patrol.example.json`](patrol.example.json) is the built-in patrol written out as
a file; copy it and edit the copy. The history page's default 「ゲイン」 choice shows
only records made at a band's default gain (see [History page](#history-page-historyhtml)),
so if you leave that gain out of a band's list, choose 「全gain集計」 there.

### The wideband scan

An entry with `scan` sweeps a wide range from time to time, to see what is there
outside the named bands.

| Key | Meaning | Allowed (default) |
|---|---|---|
| `scan` | `[low, high]` in MHz | 100 ≤ low < high ≤ 6000 |
| `dwell_per_segment` | Seconds per tuning step | 0.5–60 (2) |
| `every_minutes` | Interval between scans | 1–1440 (60) |
| `gain` | Gain during the scan | integer 0–81 (40) |

- The built-in scan covers 900–3600 MHz in 159 steps of 17 MHz, about 5.3 minutes
  in total, which takes roughly 9% of each hour from the other bands.
- It starts between band visits; the first one right after the first visit. It
  does not start while someone has control.
- Results go to the waterfall recording only, not to the utilization database or
  the history page. Read them with the tool in
  [Recorded data and HTTP API](recording.md).
- A patrol file without a `scan` entry means no scan.

### Rules for the file

- 1–64 entries, at least one of them a band.
- Save it as **UTF-8 without a BOM** (a marker some Windows tools put at the start
  of a file).
- An error in any band entry rejects the whole file: the built-in patrol is used
  and the terminal prints `patrol file ...; using built-in default`. An invalid
  `scan` entry is skipped without a message.
- Changes are picked up at the next band change; no restart is needed.

## Command-line options

`python -m ismviz --help` lists them too.

### Board and reception

| Option | Default | Meaning |
|---|---|---|
| `--port P` | — | Serial port of the board (this or `--sim`) |
| `--sim` | off | Use the simulator instead of a board |
| `--baud` | automatic | Serial speed to switch to: 1000000 or 2000000. Leave it unset on boards with a CP2102 USB-serial chip |
| `--mode` | `auto` | `look`: one frequency analysis per snapshot on the chip (modified firmware). `cap`: transfer short raw recordings to the PC (works with the official firmware). `spec`: the official firmware's on-chip spectra, which overstate occupancy. `auto`: `look` if available, else `cap` |
| `--dwell N` | 4 if the firmware supports it, else 1 | **Number** of back-to-back captures merged into one snapshot (1–63), keeping the strongest. Larger covers more time, but "present" then means "seen somewhere in that stretch". Values above 1 need the modified firmware |
| `--gain` | `preset` | `preset` (the band's default), a step number, `mid` (middle of the range) or `auto` (automatic gain control). The patrol overrides it |
| `--band` | `2g4` | First band, when the patrol is off (names above). Also the band `--log` writes |
| `--rate` | 80 | Sample rate in millions per second (the ESP32 offers 80, 40, 16). Keep the default: at 16 the mobile, DECT and wideband views have gaps |
| `--samples` | 512 | Samples per reception in `cap` mode (at least 512) |

On the board tested, gain 40 on 2.4 GHz clipped on nearby transmissions. `look`
mode cannot detect clipping; check with `--mode cap` after changing the gain.

### Analysis and patrol

| Option | Default | Meaning |
|---|---|---|
| `--window` | 30 | Time span of the live statistics, seconds |
| `--margin` | 8 | Threshold above the noise floor, dB |
| `--mask` | automatic | Frequencies left out of occupancy because the board itself produces them (spurs). On the classic ESP32: 2440 MHz in the 2.4 GHz band, multiples of 40 MHz elsewhere. `--mask` alone leaves nothing out. Giving values does not work (see [Known issues](#known-issues)) |
| `--rr-dwell` | 60 | **Seconds** per band in the patrol (use 10–3600); 0 turns the patrol off |
| `--patrol-file` | `data/patrol.json` | Patrol settings file |

### Recording and web page

| Option | Default | Meaning |
|---|---|---|
| `--db` | `ismviz-history.db` | Database for per-minute utilization; `--db=` (empty) turns it off |
| `--retention-days` | 400 | Days of records to keep; 0 keeps everything |
| `--history-dir` | `history/` next to the database | Files for the history page |
| `--waterfall-dir` | `data/waterfall` | Waterfall recording |
| `--no-waterfall` | off | Do not record waterfalls |
| `--waterfall-lossless-days` | 15 | Days kept in full detail before being compressed to summaries; 0 never compresses (and then they are never deleted) |
| `--log FILE` | none | Append channel utilization of the `--band` band to a CSV every second, only while that band is being received |
| `--http` | 8765 | Port of the web page |
| `--bind` | 127.0.0.1 | Address to listen on (IPv4) |
| `--markers` | `data/markers.json` | Marker definitions |

With `--sim`, the database and waterfall recording are off unless `--db` or
`--waterfall-dir` is given.

## Files written, and turning recording off

| Path (default) | Contents | When written |
|---|---|---|
| `ismviz-history.db` (with `-wal`, `-shm` files) | Per-minute utilization | Every 10 minutes and on a normal stop |
| `history/` | Daily files for the history page | At start and every 10 minutes |
| `data/waterfall/` | Waterfall rows | Every 10 minutes (sooner if 2 MB builds up) and on a normal stop |
| `data/markers.json` | Marker definitions | When you press 「定義を保存」 |
| the `--log` file | Utilization CSV | Every second, only if you ask for it |

Because of the 10-minute buffering, the history page and the backfilled
waterfalls lag behind by up to about 10 minutes.

**To record nothing:**

```sh
python -m ismviz --port COM3 --db= --no-waterfall
```

Write `--db=` as shown: Windows PowerShell drops an empty `""` argument.

To try the recording features with the simulator, use separate files (never point
`--sim` at your real records, since simulated data is not marked as such):

```sh
python -m ismviz --sim --rr-dwell 0 --db data/sim/sim.db --waterfall-dir data/sim/waterfall
```

The history page fills after about 10 minutes. File formats, disk use and how to
read the data: [Recorded data and HTTP API](recording.md).

## Exposing it to a network

By default only the PC running the program can open the page. To open it from
other devices on your network:

```sh
python -m ismviz --port COM3 --bind 0.0.0.0
```

Then open `http://<private IP address of that PC>:8765/`. (The address the
terminal prints, `http://0.0.0.0:8765/`, does not work.)

**There is no authentication and no encryption.** Anyone who can reach the port
can watch, download the recordings, take control, change settings, stop the
patrol, and overwrite the shared marker definitions.

- Use it only on a network you trust.
- Do not expose it through port forwarding, a public tunnel, Tailscale Funnel or
  a reverse proxy without adding authentication.
- Control (指揮権) helps cooperating users avoid getting in each other's way. It
  is not security.

The server answers only requests addressed to `localhost`, a name ending in
`.local` or `.ts.net`, or a private IP address (such as 192.168.x.x, 10.x.x.x,
172.16–31.x.x, 100.64.x.x–100.127.x.x), with the same port number as `--http`. Anything
else gets "403 Forbidden", including a bare computer name or SSH port forwarding
with a different local port. This check only guards against a web trick called
DNS rebinding; **it does not limit who can connect**.

## Stopping

Press **Ctrl+C** in the terminal. Buffered records are written before the program
ends. Closing the terminal window, killing the process or a plain service stop
(SIGTERM) can lose up to about 10 minutes of records. If you run it as a service,
have it stopped with SIGINT (for systemd, `KillSignal=SIGINT`; not tested).

## Troubleshooting

The terminal does not report problems with the board. **Look at the status line
on the web page.** The program retries every 2 seconds.

| Symptom | What to check |
|---|---|
| ⚠ and a port error in the status line | Is the `--port` name right? Is another program (a serial monitor, a second `ismviz`) using the port? |
| `no ESP-SDR firmware answering` | Is the firmware flashed? Try unplugging and reconnecting the board. Leave `--baud` unset |
| `this firmware has no LOOK command`, or a `dwell` error | The board runs unmodified firmware: remove `--mode look` / `--dwell`, or flash the modified one |
| 「観測数」 stays very small | Unmodified firmware in `cap` mode makes about 20 snapshots a second; the modified firmware about 320 |
| The page does not open | Is the program still running? If another program uses port 8765, choose another with `--http` |
| 403 Forbidden | See the allowed addresses [above](#exposing-it-to-a-network) |
| Frequencies far from the selected band, mostly noise | The wideband scan; wait about 5 minutes |
| The band changes by itself | The automatic patrol. Press 「指揮権を取る」 or start with `--rr-dwell 0` |
| `--band` or `--gain` has no effect | The patrol overrides them; add `--rr-dwell 0` |
| Control was lost unexpectedly | Page reload or navigation, one of the gain correction switches, or 10 minutes idle |
| History page says 「まだ記録がありません」 (no records yet) | Wait 10 minutes. Nothing is recorded with `--sim` or `--db=` |
| Patrol file changes are ignored | Read the terminal message; check the BOM and the allowed ranges |
| Strong signals at 2.4 GHz or in a mobile uplink band although nothing should be transmitting | Check for [the radios of the PC and of devices nearby](#placing-the-board-and-the-pcs-radios) |

## Known issues

| Issue | What happens / what to do |
|---|---|
| 「メインへ」 does not keep control | The main page opens on that band, but the Logger takes over at once and moves on after the visit time. Press 「指揮権を取る」 to stay |
| Reloading or switching pages releases control | So do 「ゲイン表示補正」, 「ゲイン合成表示」 and, in 「表示設定」, applying settings, restoring the defaults or 「説明文を再表示」 |
| The note on the all-bands page is partly wrong | It says clicking takes control and opens the main page. Clicking only switches the view |
| `--mask` with values is ignored | Nothing is masked, not even the default 2440 MHz |
| Threshold and window changes outlive your control | They stay after the Logger resumes and affect what is recorded, until restart |
| Sliders can be stale | 「しきい値」, 「集計窓」 and 「ゲイン」 show the values from when the page was opened |
| Taking control during a wideband scan | 「指揮権を取る」 leaves the screen on the 17 MHz slice being scanned, and 「帯域」 shows nothing. Choose a band |
| Main waterfall during the wideband scan | The previous band's picture is shown under the scan's frequency axis, so its labels and markers are wrong |
| 「記録CSV」 time column | It is named `time_local` but contains UTC |
| Note about "2026-12-26" on the history page | A note about a past change of default gains appears for LTE B1 (downlink and uplink) and B3 downlink. It does not concern new installations. The chart caption also says LTE blocks are 10 MHz; B42 uses 20 MHz |
| Copy buttons from another device | Browsers normally allow copying only over HTTPS or on `localhost`, so 「JSONをコピー」 and 「共有URLをコピー」 should fail over `http://` from another device (not tested). Use download and file import |
| History after a long stop | If the program was stopped for two days or more, the last minutes before the stop may be missing from the history page. Delete that day's file in `history/` and restart to rewrite it |

For recorded files, see also [Recorded data and HTTP API](recording.md).

## Button labels

| Label | Meaning | Where |
|---|---|---|
| 帯域 | Band | main, history |
| 指揮権を取る | Take control | main |
| Loggerへ返還 | Return control to the Logger | main |
| マーカー設定 | Marker settings | main |
| 定義JSONを編集 (全グループ) | Edit the definition JSON (all groups) | marker dialog |
| 定義を保存 | Save definitions | marker dialog |
| 全帯域ウォーターフォール | All-bands waterfall page | main, history |
| 連続記録 | History (continuous recording) | main |
| メイン画面 / ← メイン | Main page | history / all-bands |
| 表示設定 | Display settings | main, all-bands |
| しきい値 | Threshold | main |
| 集計窓 | Statistics window | main |
| ゲイン | Gain | main, history |
| AGC | Automatic gain control | main |
| ゲイン表示補正 | Gain correction on screen | main |
| ゲイン合成表示 | Gain-composite display | main |
| 一時停止 / 再開 | Pause / resume | main |
| 統計リセット | Reset statistics | main |
| CSV | Download the spectrum | main |
| 記録CSV | Download the history | history |
| 期間 | Period | history |
| 表示 | Colouring mode of the waterfall | main, all-bands |
| パレット | Colour palette | main, all-bands |
| 範囲 (この帯域) / 範囲 | Display range for one band | main / all-bands |
| Globalに戻す | Use the common range again | range dialog |
| 範囲をデフォルト (フロア+2〜+32 dB) に戻す | Restore the default range | palette dialog |
| ストップ追加 / 削除 | Add / remove a colour stop | palette dialog |
| サイズ | Panel size | all-bands |
| 非表示 / を戻す | Hide / show again | all-bands |
| メインへ | Open on the main page | all-bands |
| JSONをコピー / JSONをダウンロード | Copy / download settings | settings dialog |
| 共有URLをコピー | Copy a share URL | settings dialog |
| 上のJSONを適用 / ファイルから適用 | Apply the text above / apply a file | settings dialog |
| 説明文を再表示 | Show explanations again | settings dialog |
| デフォルトに戻す | Restore defaults | settings dialog |
| 閉じる | Close | dialogs |
