---
title: How it works
---

# How it works

[日本語](jp/algorithm.md) · [Documentation index](index.md)

ESPectra answers one question: **which frequencies are in use, and what
share of the time?** The ESP32 cannot listen continuously. So it takes a very
short sample of the air, sends the result to the PC, takes the next one, and
so on, a few hundred times a second. The PC checks each sample for signals
and counts. If a frequency had a signal in 20 out of 100 samples, it was in
use about 20% of the time.

It is like estimating how busy a road is by glancing out of the window many
times and counting how often a car is there. It only measures signal
strength; it does not decode anything.

This page uses the 2.4 GHz band (Wi-Fi, Bluetooth) as the worked example. All
bands are processed the same way, and the differences are listed where they
matter. It describes the modified firmware (receive mode `look`); the other
modes are compared [near the end](#receive-modes).

## Words used on this page

| Word | Meaning |
|---|---|
| Band | A frequency range that ESPectra handles as one unit, for example 2400–2483.5 MHz |
| Tuning | One setting of the receiver's centre frequency. A wide band needs several |
| Snapshot | One short reception |
| Cell | A 0.5 MHz wide step of the frequency axis |
| Noise floor | The level a cell reads when nothing is transmitting |
| Threshold | Noise floor plus a margin (8 dB). Anything above it counts as a signal |
| Occupancy | For each cell, the share of snapshots above the threshold |
| Channel utilization | The same share for a whole channel, such as a Wi-Fi channel |
| Gain | How strongly the receiver amplifies what it picks up. It is a step number in the chip, not a value in dB |
| Automatic patrol | ESPectra cycling through the bands by itself and recording them |
| Control | The right to change the band and gain. It is normally held by the Logger, the part of the program that patrols; a person can take it over |
| dB, dBFS | dB (decibel) is a logarithmic unit of strength; +10 dB is ten times the power. dBFS is measured from the largest value the receiver can represent, so readings are negative |

## The whole chain

```mermaid
flowchart TB
  subgraph board["ESP32 board (modified firmware)"]
    T["Radio receiver<br/>set to one tuning and one gain"]
    S["Snapshot: receive for<br/>12.8 millionths of a second<br/>(4 short pieces back to back)"]
    F["Split each piece into frequencies (FFT)<br/>and keep the strongest value of each"]
    C["Pack into 107 bytes"]
    T --> S --> F --> C
  end
  subgraph pc["PC program (Python)"]
    P["Automatic patrol<br/>picks the band and gain,<br/>runs the hourly wideband scan"]
    U["Check for transmission errors<br/>and unpack"]
    B["Average into cells<br/>0.5 MHz wide"]
    N["Estimate the noise floor<br/>of each cell"]
    J["Signal in this snapshot?<br/>Yes if more than 8 dB<br/>above the noise floor"]
    O["Count over the last 30 seconds:<br/>occupancy and channel utilization"]
    M["Merge the gains into one picture<br/>(screen only)"]
    R[("Records on disk:<br/>utilization per minute,<br/>signal strength over time")]
    U --> B --> N --> J --> O
    O --> M
    O --> R
    B --> R
  end
  subgraph web["Web browser"]
    V["Main page (one band, live)<br/>and all-bands page"]
    H["History page"]
  end
  C -- "USB serial cable, 460800 bit/s" --> U
  P -- "which frequency, which gain" --> T
  M -- "live updates" --> V
  R -- "recent part of the waterfall" --> V
  R -- "history files" --> H
  V -. "take or return control" .-> P
```

The board only converts what it receives into strength per frequency. All
decisions are made on the PC. The board never averages snapshots together, so
the threshold can be chosen on the PC, and a short burst is not smeared over
the quiet moments around it.

## Covering a band

The board samples the air 80 million times a second (80 MS/s) through a
50 MHz analog filter. One tuning therefore shows a slice of the spectrum
around its centre frequency, and a wider band is covered by switching between
tunings. The PC stays on each tuning for 100 ms, taking snapshots, then moves
to the next.

At 2.4 GHz the slice from 22 MHz below the centre to 22 MHz above it (44 MHz)
is used, so two tunings are enough.

| Tuning | Centre | Part used |
|---|---|---|
| 1 | 2422 MHz | about 2400–2444 MHz |
| 2 | 2462 MHz | about 2440–2483.5 MHz |

### The sensitivity window

The DECT (cordless phone) and LTE (mobile phone) bands, and the wideband
scan, use only a **17 MHz window: from 14 MHz below the centre to 3 MHz above
it**. The reason is that, away from 2.4 GHz, the receiver does not respond
evenly across the 44 MHz.

This was measured on 2026-12-26 on LTE band 3 (about 1.8 GHz), by moving one
tuning from 1810 to 1840 MHz in 5 MHz steps. A dip in the reading did not stay
at one frequency but moved with the tuning:

- from −14 to +3 MHz around the centre, sensitivity held;
- from +4 to +9 MHz, there was a deep dip;
- beyond +10 MHz, what appeared was largely a false copy (an image) of what
  was inside the window.

No such dip was seen at 2.4 GHz, so the Wi-Fi bands keep the full 44 MHz. The
window was measured on band 3 and is applied to the other DECT and LTE bands
without a separate measurement for each.

### Tunings per band

LTE bands are numbered (B1, B3 and so on). "Uplink" is the direction from
phone to base station, "downlink" from base station to phone. The names in `code style` are used on the command line and in
patrol settings.

| Band | MHz | Part used per tuning | Tuning centres (MHz) |
|---|---|---|---|
| 2.4 GHz `2g4` | 2400–2483.5 | 44 MHz | 2422, 2462 |
| 5 GHz `5g` | 5170–5835 | 44 MHz | 16 tunings, 5192 to 5813 (needs an ESP32-C5, which is not supported yet) |
| DECT `dect` | 1893.65–1906.35 | 17 MHz | 1906 |
| LTE B8 uplink `lte_b8_ul` | 880–915 | 17 MHz | 894, 903, 912 |
| LTE B8 downlink `lte_b8` | 925–960 | 17 MHz | 939, 948, 957 |
| LTE B3 uplink `lte_b3_ul` | 1710–1785 | 17 MHz | 1724, 1738, 1753, 1768, 1782 |
| LTE B3 downlink `lte_b3` | 1805–1880 | 17 MHz | 1819, 1834, 1848, 1862, 1877 |
| LTE B1 uplink `lte_b1_ul` | 1920–1980 | 17 MHz | 1934, 1948, 1963, 1977 |
| LTE B1 downlink `lte_b1` | 2110–2170 | 17 MHz | 2124, 2138, 2153, 2167 |
| LTE B40 `lte_b40` | 2300–2400 | 17 MHz | 6 tunings, 2314 to 2397 |
| LTE B41 `lte_b41` | 2496–2690 | 17 MHz | 12 tunings, 2510 to 2687 |
| LTE B42 `lte_b42` | 3400–3600 | 17 MHz | 12 tunings, 3414 to 3597 |

The automatic patrol leaves out B40 and 5 GHz. In Japan, only 2330–2370 MHz of B40 has been
[assigned to a mobile operator](https://www.soumu.go.jp/menu_news/s-news/01kiban14_02000545.html) (KDDI with Okinawa Cellular, 2022).

### Receiving outside 2.4 GHz

The classic ESP32 is a 2.4 GHz radio. The firmware it is based on,
[ESP-SDR](https://github.com/ESPARGOS/esp-sdr), accepts any whole MHz as a
tuning request. For requests from 1842 to 2209 MHz it uses a second method: it
runs the chip's frequency generator (PLL) at 6/5 of the frequency and switches
in a 5/6 divider. Other frequencies are simply tried directly.

**An accepted request does not mean that the chip really tuned there**, and
there is no reliable indication either way. The ESP-SDR project's own
[test with a signal generator tone](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65bb62f2d9427ee33c2c3b627427e729294/docs/rx-controls.md)
on one ESP32 found the tone at frequencies from 1850 to 2850 MHz but not at
2950 MHz, and reports nothing received at 1500–1800 MHz. So B8, B3 uplink, the
part of the B3 downlink below 1850 MHz and B42 are outside the range that
test confirmed. For what was actually received here, band by band, see
[What can be received](measurements.md).

## Inside the board: the `LOOK` command

The firmware is ESP-SDR plus one command, `LOOK`
([look.patch](https://github.com/kototoibashi/espectra/blob/master/firmware/look/look.patch)).
For the requested time it repeats the following.

1. **Receive.** Store a run of samples in memory. Each sample is a pair of
   numbers (called I and Q) that together describe the radio wave at one
   instant.
2. **Split into frequencies.** Cut the run into pieces of 256 samples (3.2 µs,
   millionths of a second). Each piece goes through a smoothing window (Hann)
   and an FFT, a calculation that gives the strength at each frequency in steps
   of 312.5 kHz. Each of these steps is a "bin".
3. **Remove the centre spike.** This type of receiver leaks a constant offset
   into the exact centre of each tuning. The PC tells the chip to estimate and
   subtract it in every FFT.
4. **Keep the strongest.** For each bin, keep the largest value among the
   pieces.
5. **Compress.** Convert to steps of 0.5 dB and keep only 141 bins (21.875 MHz
   on each side of the centre). Send the smallest value once, and each bin as
   its difference from it (6 bits, 0–63 dB). The three centre bins are not
   considered when looking for the smallest.
6. **Send.** Group up to 8 snapshots, add a checksum, and send them over the
   serial link while the next FFT is being computed.

### `--dwell`: how long one snapshot is

`--dwell` is **the number of pieces combined into one snapshot, not a time in
seconds** (the `dwell` in patrol settings and `--rr-dwell` are something else:
seconds spent on a band). The default is 4 with the modified firmware, so one
snapshot covers 4 × 3.2 = 12.8 µs. The data sent per snapshot does not change.

- A snapshot then means "seen somewhere in these 12.8 µs". Where short packets
  are sparse, larger values give higher utilization.
- The strongest of several noise readings is higher than a single one. The
  [noise floor calculation](#noise-floor) corrects for this.

Measured by the author on the 2.4 GHz band:

| `--dwell` | Snapshots per second | Share of time listened | Median bin, noise only | Rise over `--dwell 1` |
|---|---|---|---|---|
| 1 | about 340 | 0.11% | −63.3 dBFS | (reference) |
| 4 | about 320 | 0.41% | −59.1 dBFS | predicted +4.2 dB, measured +4.2 dB |
| 16 | about 160 | 0.82% | −56.8 dBFS | predicted +6.6 dB, measured +6.5 dB |
| 63 | about 50 | 1.05% | −55.3 dBFS | predicted +8.1 dB, measured +8.0 dB |

In the same comparison, the utilization of the Wi-Fi access point's channel
rose with traffic at every setting. At 16, the top of channel 6
(2440–2444 MHz), which does not overlap that channel, also rose during traffic
(15% to 24%). The skirt of the strong transmission is the suspected cause; this
has not been verified.

### What limits the snapshot rate

One snapshot is 107 bytes on the wire. The serial link at 460800 bit/s carries
about 46 kB a second, so the ceiling is roughly 430 snapshots a second.
Measured: about 390 with the command alone, 320–340 with a measurement tool,
and about 270 while the browser display is running. Sending only 21 bins gave
about 560, after which receiving and FFT set the limit.

Each reception takes about 1.3 ms of the chip's time however short the signal
piece is. The ESP-SDR routine fills and checks its whole 16384-word buffer
every time, which is thought to be most of this. Each FFT with packing takes
about 0.22 ms more.

When the link cannot keep up, snapshots taken after the group of 8 is full are
thrown away. The DECT and LTE bands use only 54 of the 141 bins sent, so part
of the link capacity is wasted there.

## On the PC

### Unpacking

A block whose checksum does not match is discarded, and reading resumes at the
next block. The chip's FFT comes out mirrored in frequency, so the PC reverses
the bin order. Values are converted with `dBFS = code / 2 − 84.3`, the same
offset as the official ESP-SDR viewer. **The dB values are not calibrated** and
do not give absolute power.

### Cells

The single centre bin of each tuning is replaced by the median of the two bins
on either side. The band is then divided into 0.5 MHz cells (167 cells for
2.4 GHz), and the power of the one or two bins in each cell is averaged. The
result is a table with one row per snapshot and one column per cell. Rows older
than 30 seconds (`--window`) are dropped.

### Spur masks

A spur is a false signal that the board itself generates. On the classic ESP32,
spurs appear at multiples of 40 MHz, the frequency of the board's crystal.
ESPectra excludes the cells around them.

| Band | Masked frequencies (MHz) |
|---|---|
| 2.4 GHz | 2440 only |
| DECT | none |
| LTE B8 uplink / downlink | 880 / 960 |
| LTE B3 uplink / downlink | 1720, 1760 / 1840, 1880 |
| LTE B1 uplink / downlink | 1920, 1960 / 2120, 2160 |
| LTE B40 | 2320, 2360, 2400 |
| LTE B41 | 2520, 2560, 2600, 2640, 2680 |
| LTE B42 | 3400, 3440, 3480, 3520, 3560, 3600 |
| 5 GHz | none (masks are automatic only on the classic ESP32) |

Each mask removes the cell on either side of the frequency (1 MHz in total, or
one cell at the edge of a band). Masked cells are left out of occupancy and
channel utilization; they are still drawn in the spectrum and still used in the
noise floor estimate. Some of them lie inside real transmissions, such as
1840 MHz in the B3 downlink and 2120 and 2160 MHz in the B1 downlink, so those
spots are not counted either.

The 2440 MHz line at 2.4 GHz does not move when the tuning changes and never
stops, so it is presumed to be leakage from the board. This has not been
checked further, for example by removing the antenna.

## Noise floor

The receive filter makes the noise level differ from frequency to frequency,
so the floor is estimated separately for every cell of every tuning.

1. **Take the 20th percentile over time**: the level that one snapshot in five
   stays below. Transmissions are not always present, so the low readings are
   likely to be noise only. At most about 3000 snapshots are sampled for this.
2. **Convert it to the average noise power** of a single FFT. How far the 20th
   percentile is from that average depends on `--dwell` and on whether the cell
   holds one bin or two.

   | | 1-bin cell | 2-bin cell | How it is obtained |
   |---|---|---|---|
   | `--dwell 1` | −6.5 dB | −5.0 dB | A standard approximation (Wilson–Hilferty) |
   | `--dwell 4` (default) | +0.4 dB | +1.4 dB | A simulation of "strongest of 4" with a fixed random seed |

   The table shows the 20th percentile relative to the average, and that amount
   is subtracted from it. With one piece per snapshot the low readings are far
   below the average, so the estimate goes up. With the default, keeping the
   strongest of 4 has already pushed them above it, so the estimate goes down.
3. **Cap it.** A cell that is busy almost all the time has signal even in its
   low readings, and would hide itself. A reference is taken for each tuning
   (the 30th percentile across its cells), the lowest reference of all tunings
   in the band is used, and no cell's floor may exceed it by more than 4 dB.
4. **Raise it for `--dwell` above 1**, so that noise alone crosses the
   threshold about as rarely as with a single FFT:

   ```
   raise = 10 · log10(1 + ln(dwell) / 10^(margin / 10))  dB
   ```

   With the 8 dB margin this is 0 dB at 1, 0.86 dB at 4, 1.58 dB at 16 and
   2.19 dB at 63. The "noise floor" shown on screen includes it.

If a whole band is permanently full, the floor still comes out too high and
occupancy too low.

## Deciding and counting

| Quantity | Definition |
|---|---|
| Signal present | Cell level above noise floor + 8 dB (`--margin`) |
| Occupancy | Snapshots with a signal ÷ all snapshots, per cell, over the last 30 s |
| Channel utilization | Share of snapshots in which at least 2 cells (1 MHz) of the channel had a signal |
| Spectrum lines | Latest, average, max hold, noise floor, threshold |
| Max hold | Each peak is held for 60 s, then falls by 1 dB a second |
| Waterfall on screen | Each new line is the maximum of each cell since the previous screen update |

A single noise-only bin crosses the threshold in about 0.2% of snapshots. A
channel needs two cells, so one noisy cell cannot make it busy. When pure
simulated noise is fed through the analysis code, the 2.4 GHz channels read
about 0.1–0.3% busy.

## Channels

| Band | Channels | Width | Numbering |
|---|---|---|---|
| 2.4 GHz | Wi-Fi ch1–13 | 20 MHz | Centre = 2407 + 5 × number (MHz) |
| 5 GHz | 25 Wi-Fi channels: 36–64, 100–144, 149–165 | 20 MHz | Wi-Fi channel number |
| DECT | 7 carriers, 0–6 | 1.728 MHz | Centre = 1895.616 + 1.728 × number (MHz). The screen labels them in MHz |
| LTE | Fixed blocks | 10 MHz (B42: 20 MHz) | Centre frequency in MHz |

**The LTE "channels" are not the operators' carriers.** They are equal blocks
counted from the lower edge of the band:

| Band | Block centres (MHz) | Part in no block |
|---|---|---|
| B8 uplink / downlink | 885–905 / 930–950 | 910–915 / 955–960 |
| B3 uplink / downlink | 1715–1775 / 1810–1870 | 1780–1785 / 1875–1880 |
| B1 uplink / downlink | 1925–1975 / 2115–2165 | none |
| B40 | 2305–2395 | none |
| B41 | 2501–2681 | 2686–2690 |
| B42 | 3410–3590 | none |

### A channel may be only partly visible

A channel is judged from **one tuning only**, the one that sees most of it;
parts from two tunings are not combined. At 2.4 GHz:

| Wi-Fi channel | Judged on |
|---|---|
| 1–4, 9–13 | the whole 20 MHz |
| 5 | the whole 20 MHz except the masked cells |
| 6 | 2427–2444 MHz (masked cells excluded) |
| 7 | 2432–2444 MHz (masked cells excluded), 12 of its 20 MHz |
| 8 | 2440.5–2457 MHz |

The other bands have the same effect. A 10 MHz LTE block is judged on 10 to 20
of its 20 cells; a 20 MHz B42 block, wider than the 17 MHz window, on 19 to 34
of its 40; a DECT carrier on 2 to 4 cells.

Neighbouring Wi-Fi channels overlap, so they count each other's traffic:
traffic on ch11 also raises ch8–13. Narrow signals such as Bluetooth Low Energy
are counted too.

## Gain

Gain is how strongly the receiver amplifies. With too little, weak signals sink
into the noise; with too much, strong signals distort and the noise rises. The
best value differs from band to band, so each band has a **preset**. Choosing a
band by hand applies its preset.

| Band | Preset | Patrol uses | Screen correction per gain step (dB) |
|---|---|---|---|
| 2.4 GHz | 20 | 10, 20, 30 | 0.95 |
| DECT | 25 | 15, 25, 35 | 0.67 |
| LTE B1 downlink | 35 | 25, 35, 45 | 0.52 below preset, 0.82 above |
| LTE B1 uplink | 40 | 30, 40, 50 | 0.8 (provisional) |
| LTE B3 downlink | 35 | 25, 35, 45 | 0.42 below preset, 0.80 above |
| LTE B3 uplink | 40 | 30, 40, 50 | 0.67 |
| LTE B8 uplink and downlink, B42 | 50 | 40, 50, 55 | 0.8 (provisional) |
| LTE B40 | 40 | (not patrolled) | 0.8 (provisional) |
| LTE B41 | 40 | 30, 40, 50 | 0.77 |
| 5 GHz | 20 | (not patrolled) | 0.8 (provisional) |

The presets come from the author's measurements of 2026-12-25 and 26: at 2.4 GHz
occupancy jumped at gain 30; DECT was flat from 15 to 35; the B1 and B3
downlinks saturated at 40; the B1 uplink at 55 was dominated by spurs; the B3
uplink flattened from 40 to 50. B41, B8 and B42 showed no structured signal, so
their presets are placeholders.

`--gain` defaults to `preset`. It only applies to the starting band when the
patrol is off (`--rr-dwell 0`).

### Gain interleaving

No single gain suits weak and strong signals at once. During each patrol visit,
ESPectra therefore **changes the gain every second**, cycling through preset
−10, preset and preset +10 (kept within 5 to 55). Each gain keeps its own 30 s
statistics and its own records. When a person takes control, the gain stops
changing.

### Gain-composite display

Raising the gain raises signals on the graph, but the noise floor of the
digital numbers stays where it is (measured on 2026-12-26). Changing the gain
every second would therefore make the spectrum and waterfall flicker. While
interleaving, the screen merges the three gains as follows.

1. **Correct to the preset.** The latest, average and max-hold lines are shifted
   by `(gain − preset) × correction` from the table above. The corrections are
   approximate. The floor and threshold are not shifted.
2. **Ignore saturated readings** (−3 dBFS or higher).
3. **Where there is a signal**, latest and max hold take the largest corrected
   value among the gains, and average takes the median. For latest and max hold,
   "signal" means more than 14 dB above the floor, because noise peaks alone
   reach about 7–11 dB above it; for average it means above the threshold.
4. **Where there is none**, the highest unsaturated gain supplies the
   background.
5. **Where every gain is saturated**, the previous value is kept.

The floor, occupancy and channel utilization on screen are the median of the
three gains, smoothed over a few cycles. So **during the patrol, the percentages
on screen are not those of any one gain**. Recordings are not merged: they keep
each gain's values without correction.

On the main page, unticking 「ゲイン合成表示」 (gain-composite display) shows the
current gain with the correction only; unticking 「ゲイン表示補正」 (gain display
correction) shows uncorrected values. The older part of the on-screen waterfall,
which is filled from the records, is merged in 3-second groups with the same
idea. Programs reading the live stream can ask for the same two settings with
`/events?composite=0` and `/events?normalize=0`.

So that the graph does not jump, the spectrum's vertical axis widens at once
but narrows only after the data has stayed in a smaller range for 30 s.

## Wideband scan

Once an hour the automatic patrol sweeps **0.9 to 3.6 GHz**, to show what lies
outside the chosen bands.

- 159 tunings, each giving its 17 MHz window, 2 s each: about 5.3 minutes.
- Gain 40.
- Only signal strength is recorded, as rows in the waterfall files under the
  band name `survey` (5400 cells of 0.5 MHz, about 318 rows per scan). There is
  no occupancy or utilization, and no page draws the result; see
  [Recorded data](recording.md) for reading the files.
- It starts between two patrol visits, the first time about a minute after
  start-up. It does not start while a person has control, and taking control
  stops it.
- It reduces patrol time by about 9%.

A tuning request being accepted does not mean that anything can be received
there. In the author's sweep of 2026-12-26 (gain 30, at night, with the board's
2.4 GHz antenna), the noise level showed the receiver reacting from about 1.05
to 2.55 GHz and flat outside that. This range differs from the ESP-SDR tone test
[quoted above](#receiving-outside-24-ghz). Read a quiet part of the scan as
"nothing seen", not as "nothing there".

## Accuracy

The standard error says roughly how far a measured value is likely to be from
the true one. If snapshots were independent of one another, the standard error
of an occupancy `p` measured from `N` snapshots would be `√(p(1−p)/N)`. The table
gives rough figures for `p` = 20% and a 30 s window, calculated from about 300
snapshots a second.

| Situation | Snapshots per tuning | Standard error (percentage points) |
|---|---|---|
| Person in control, DECT (1 tuning) | about 9000 | about 0.4 |
| Person in control, 2.4 GHz (2 tunings) | about 4000 | about 0.6 |
| Person in control, B41 or B42 (12 tunings) | about 750 | about 1.5 |
| Patrol, 2.4 GHz, each gain | about 1500 | about 1 |
| Patrol, B41 or B42, each gain | about 250 | about 2.5 |

Real errors are larger, because traffic comes in bursts and neighbouring
snapshots tend to agree.

**Long-term records are a sample too.** With the default patrol each band is
visited for 60 s about five times an hour. The first 3 s of a visit and the
first 0.5 s after each gain change are not recorded, which leaves about 9.5 s of
snapshots per gain per visit. Activity between visits is not seen at all.

### Periodic signals

Counting works only if the signal does not keep step with the snapshots. Wi-Fi
access points announce themselves every 102.4 ms (beacons). In a comparison
that alternated 25 ms observations, the utilization of a signal at 2422 MHz with
a period of about 102 ms (presumably a beacon) differed by more than a factor of
two between conditions. The normal 100 ms per tuning covers nearly one full
period and is barely affected.

To check that utilization follows real traffic, see the correlation
measurements in [What can be received](measurements.md).

## Receive modes

`--mode auto` (default) uses `look` if the firmware has it, otherwise `cap`.

| Mode | What the board sends | One snapshot | Notes |
|---|---|---|---|
| `look` | Strength per frequency, 107 bytes | 3.2 µs × `--dwell` (default 12.8 µs) | Many snapshots. Distortion from too much gain (clipping) cannot be detected |
| `cap` | The raw samples, 512 of them (1 kB) | 6.4 µs | Works with unmodified ESP-SDR. The PC does the FFT. Clipping is visible |
| `spec` | ESP-SDR's own averaged spectrum | varies | Bursts read too high (measured: 40% shown as 85%) |

## Limits

- The receiver listens about 0.4% of the time. Individual short packets are
  missed; only shares are estimated.
- dB values are not calibrated.
- Nothing is demodulated: you cannot tell what kind of transmission it is.
- Occupancy figures have not been compared with another measuring instrument.
- **Signals can appear at the wrong frequency.** At 40 MS/s with the analog
  filter wide open, strong Wi-Fi also showed up 40 MHz lower; 80 MS/s with a
  50 MHz filter removed that. The lower part of B41 (2496–2550 MHz) is very
  likely a copy of the 2.4 GHz band. Whether LTE signals fold into the 2.4 GHz
  band has not been checked.
- Whether the frequencies shown for B3 are correct is unverified.

## Known issues

- `--mask` with frequencies does not work. The values are ignored, **and the
  built-in masks are removed as well**, the same as giving `--mask` alone.
- A recorded waterfall row is not the maximum over its whole second. It holds
  only the peaks since the last screen update (at 2.4 GHz, about one sweep in
  five). Utilization records are not affected.
- DECT carrier 6 is judged on only 2 cells, both of which must have a signal,
  because the DECT cells stop at 1906.15 MHz.
- DECT, LTE and the wideband scan need `--rate 80` (default) or `40`. At 16 the
  17 MHz window cannot be covered and parts of a band read as silent.
- Switching 「ゲイン合成表示」 or 「ゲイン表示補正」 while you have control hands
  control back to the Logger.
- With either box unticked, the older part of the waterfall is still merged.
- The 5 GHz band needs an ESP32-C5, which is not supported yet; from reading the code,
  connecting one is expected to fail.

## Appendix: wire format

Integers are little-endian. The PC sends `DC 0` once (remove the centre offset
in every FFT) and then one `LOOK` per tuning. Firmware with the command lists
`LOOK` and `LOOKMAX` in its reply to `CAPS`.

```
Request  LOOK <ms> <rate> <n> <half> [dwell]\n
Reply    LOOK <n> <rate_hz> <half> <freq_mhz>\n
Block    "LKB1" | u32 block number | u32 snapshots taken so far | u8 records
         | u8 half | u16 0 | records... | u32 CRC32 of everything before it
Record   u8 smallest code | (2*half+1) values of 6 bits, packed from the low bits
End      LOOKEND <status> <snapshots> <records sent> <elapsed µs> <µs spent receiving>\n
```

| Field | Values |
|---|---|
| `ms` | Run time, up to 86400000. 0 runs until stopped |
| `rate` | A code, not Hz: 0 = 80 MS/s, 1 = 40, 6 = 16 |
| `n` | FFT size, 256 or 512 |
| `half` | Bins sent on each side of the centre, 1 to `n`/2 − 1. The PC asks for 70 at 80 MS/s |
| `dwell` | 1 (default) to 16380/`n`, that is 63 at 256 |
| `status` | 0 finished, 1 reception failed, 7 serial output stalled |
| Errors | `ERR look_args`, `ERR spectrum_memory` |

A code is in steps of 0.5 dB. Each 6-bit value is the difference from the
smallest code in steps of 1 dB (0–63), so the PC computes
`code = smallest + 2 × value` and `dBFS = code / 2 − 84.3`. A record is
1 + ⌈(2 × `half` + 1) × 6 / 8⌉ bytes, 107 at `half` = 70. A block holds at
most 8 records. Bins run in the chip's order, mirrored relative to the radio
frequency.
