---
title: What can be received
---

# What can be received

[日本語](jp/measurements.md) · [Documentation index](index.md)

Which radio bands can an ESP32 actually receive? This page gives the answer found so far, the evidence behind it,
and how to repeat the Wi-Fi measurements yourself. It helps you decide which bands are worth recording.

All results come from one board (original ESP32, ESP32-D0WDQ6 chip with a CP2102 USB-serial chip) at one fixed indoor
location in Japan, measured in December 2026. Other boards, antennas and places may give different results.

## Terms on this page

| Term | Meaning |
|---|---|
| LTE, B1, B3, ... | LTE is the 4G mobile phone system. B1, B3 and so on are its frequency band numbers |
| DECT | The radio standard used by cordless phones |
| Carrier | One radio frequency that a transmitter uses |
| Snapshot | One very short reception. ESPectra takes many of them one after another |
| Cell | A 0.5 MHz wide slice of frequency |
| Noise floor | The estimated level of the background noise when no signal is present |
| Occupancy | For each cell, the share of snapshots in which the level was above the threshold (noise floor + 8 dB by default) |
| Channel utilization | The same idea per channel (a Wi-Fi channel, a cordless-phone carrier or a fixed block of an LTE band) |
| Gain | Receiver amplification, given as a step number of the chip (not dB) |
| Preset gain | The gain ESPectra uses for a band unless you choose another |
| dBFS | Level relative to the largest value the receiver can represent. It is not calibrated to real power |
| Downlink (DL), uplink (UL) | Mobile tower to phone, and phone to tower |
| Spur | A false signal made by the board itself |
| Alias (copy) | A real signal that shows up at a frequency where it is not |
| Tuning | Setting the centre frequency of the receiver |
| Sweep | A measurement that steps through frequencies or gains one after another |
| Cell monitor | A screen or app on a phone that shows the band and frequency in use (how to open it differs by model) |
| Patrol | ESPectra cycling through the bands on its own, recording each |

Operator labels used in the figures: DCM = NTT Docomo, KDD = KDDI (au), SBM = SoftBank, RKT = Rakuten Mobile,
UQ = UQ Communications. WCP and BWA mark other Japanese allocations inside LTE band 41.

## Verdict per band

| Band | Used by | MHz | Status |
|---|---|---|---|
| 2.4 GHz | Wi-Fi, Bluetooth, microwave ovens | 2400–2483.5 | Received (follows traffic generated from a PC) |
| DECT | Cordless phones | 1894–1906 | Received (estimated to be about 7.5 dB less sensitive than at 2.4 GHz) |
| LTE B1 downlink | Mobile tower → phone | 2110–2170 | Received |
| LTE B3 downlink / uplink | Tower → phone / phone → tower | 1805–1880 / 1710–1785 | Signals are visible; whether the displayed frequencies are correct is unverified |
| LTE B41 | Mobile (both directions on one frequency) | 2496–2690 | Partly; what appears in the lower part is likely a copy of 2.4 GHz |
| LTE B1 uplink | Phone → tower | 1920–1980 | No signal confirmed |
| LTE B8, B42 | Mobile (900 MHz, 3.5 GHz) | 880–960, 3400–3600 | Not received |
| 920 MHz, 5 GHz | IoT devices, Wi-Fi | — | Not received by the original ESP32 (newer 5 GHz-capable chips are not supported yet; we would like to support them) |

B8 and B42 are still part of the default patrol. You can remove them in the patrol file ([Usage](usage.md)).

LTE B40 (2300–2400 MHz) can be selected by hand. It is not patrolled and is not judged here. In Japan, only
2330–2370 MHz of it has been [assigned to a mobile operator](https://www.soumu.go.jp/menu_news/s-news/01kiban14_02000545.html) (KDDI with Okinawa Cellular, 2022).

### What counts as "received"

The chip accepting a tuning request does not mean it receives that frequency, and a flat noise floor is no evidence
either. A signal was treated as real when it stayed at the same frequency after the tuning was moved by ±10 MHz or
the receive filter was narrowed to 12 MHz, or when it agreed with an independent observation (generated traffic, or
the cell monitor of a mobile phone).

### A condition that affects older figures

Outside 2.4 GHz, one tuning is only reliable from 14 MHz below to 3 MHz above its centre frequency. This was measured
on LTE band 3 on 2026-12-26, and DECT and all LTE bands have been tuned accordingly since then. Figures taken before that (the gain sweep of
2026-12-25, among others) can be too low for frequencies outside that range. The details are in the
[band survey log](band-survey-2026-12-25.md).

### 2.4 GHz: received

- Channel utilization follows traffic generated from a PC (see [below](#wi-fi-traffic-correlation)).
- A wideband sweep at gain 30 showed strong signals: a maximum of −9.3 dBFS at 2436 MHz, and −22.8 dBFS at 2480 MHz,
  one of the channels Bluetooth Low Energy devices use to announce themselves.
- A running microwave oven: the peak wandered over 2462–2483 MHz and reached +1.7 dBFS. Utilization of Wi-Fi
  ch8–13 was 43–47%, while the occupancy of any single cell was at most 19%. It hits somewhere within a 20 MHz width
  without staying on one frequency.

### DECT: received

- Carriers appear on the expected grid, 1895.616 MHz plus multiples of 1.728 MHz. One was found at 1902.528 MHz and
  moved to 1895.616 MHz after a restart, as a cordless phone that picks its channel would.
- Sensitivity is about 7.5 dB lower than at 2.4 GHz (estimated from the noise floor).
- Occupancy while the phone was idle: about 1.3–4.2%. An idle base station sends in one of 24 time slots, so the
  theoretical maximum is 4.17%. During a call it rose to a 1-minute average of 5.39%, maximum 12.5%.
- These occupancy figures were taken on 2026-12-25, before the tuning change described above.

### LTE B1 downlink: received

- Blocks match the Japanese allocations: KDD 2111–2128 MHz, DCM 2135–2149 MHz, SBM 2151–2168 MHz.
- The signal at 2136–2149 MHz stayed in place when the tuning, filter width and sample rate were changed.
- 2130–2135 MHz, reserved for direct satellite-to-phone service, shows as a notch about 9 dB deep (about −62 dBFS
  against about −53 dBFS on both sides; median of recorded rows at gain 35 and 40).
- Occupancy was 55–65% in the daytime and 43–50% at night. The gain and dates of this figure are not recorded in this
  repository.

### LTE B3: signals visible, frequencies unverified

Supporting evidence:

- Signals at 1830–1844 MHz (downlink) and 1758–1779 MHz (uplink) stayed in place when the tuning and filter width were
  changed.
- A phone's cell monitor showed a 20 MHz wide channel centred at 1815.0 MHz (1805–1825) and a 15 MHz wide channel
  centred at 1852.5 MHz (1845–1860).
- After the tuning change of 2026-12-26, the shape agrees with the allocations: almost flat over 1805–1843 MHz, a drop
  at 1844 MHz, a weak signal above it and almost nothing above 1860 MHz. The uplink is almost flat over the whole range.

Why it is still unverified:

- No test with a signal of known frequency has been made.
- The project the firmware is based on reports, for a test with a transmitted tone, that the ESP32 received from 1850 to
  2850 MHz and that nothing was received at 1500–1800 MHz
  ([ESP-SDR, rx-controls.md](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65bb62f2d9427ee33c2c3b627427e729294/docs/rx-controls.md)).
  The B3 uplink and the lower part of the B3 downlink lie below 1850 MHz.

### LTE B41: partly

- A signal near 2571 MHz moved to 2602 MHz when the sample rate was changed, so it was a copy.
- The even rise over 2496–2550 MHz is very likely a copy of the 2.4 GHz band.
- A hump at 2545–2575 MHz (the WCP allocation) may be real. This has not been proven.

Treat nothing in this band as proven without further checks.

### LTE B1 uplink: no signal confirmed

In the night sweep the maximum occupancy was 2.2% at gain 20 and 1.5% at gain 40. At higher gain only a spur at
1960 MHz appeared.

Uplink is harder to see than downlink to begin with: a phone transmits with much less power than a tower, only while it
is sending, and only in part of the band. The sweep above was taken at night without making any nearby phone transmit.
There is a good chance that uploading or calling from a phone close to the board makes it visible (not tested yet).
When you try it:

- Check in the phone's cell monitor that the phone is using that band.
- A phone that is too close can saturate the receiver and produce copies at other frequencies. Start at about 1 m, and
  lower the gain if needed.

The same applies to the B3 uplink, where the frequencies themselves are still unverified. The B8 uplink is not expected
to appear however close the phone is, because the board does not receive that range.

### LTE B8: not received

- A phone's cell monitor showed a strong 10 MHz wide downlink at 955.0 MHz and a strong 15 MHz wide downlink at
  875–890 MHz (LTE B19, which partly overlaps ESPectra's B8 uplink range). The ESP32 showed nothing.
- A comparison with another receiver (an RTL-SDR) also found real B8 and B19 signals. The record of that comparison is
  not in this repository.
- In the night sweep the noise floor stayed flat (maximum occupancy 0.7–1.5% at gain 20 and 40).

### LTE B42: not received

The noise floor stayed at −67.3 dBFS (maximum occupancy 0.7%) at both gain 20 and 40, although the phone's cell
monitor showed a weak signal at 3490.1 MHz.

### 920 MHz and 5 GHz: not received

Nothing but flat noise appeared at tuning frequencies up to 1000 MHz or from 2600 MHz upward, including 5 GHz Wi-Fi
(5.18–5.825 GHz).

### Uses that could not be checked at the observation site

The following uses could not be checked because of the observation site (frequencies are Japanese allocations). The
chance of receiving them is an estimate from the measurements at nearby frequencies.

| Use | MHz | Band in the UI | Chance of receiving it |
|---|---|---|---|
| Private PHS | 1893.5–1906.1 | DECT | High (DECT in the same range is received) |
| Private BWA (AXGP) | 2575–2595 | LTE B41 | Unknown (slightly above the roughly 2.55 GHz up to which the sweep showed anything but flat noise) |
| TV relay links (FPU), 2.3 GHz | 2330–2370 | LTE B40 (select manually) | Unknown (also assigned to mobile phones, so the two must be told apart) |
| TV relay links (FPU), 1.2 GHz | 1240–1300 | Wideband scan only | Low (no signal near here has been confirmed as real) |

DECT, private PHS and sXGP (private LTE) share the 1.9 GHz band and are hard to tell apart from strength alone. TV
relay links transmit only while a broadcast relay is in progress.

### How far the tuning reaches

A sweep of tuning frequencies (gain 30, at night, 2.4 GHz PCB antenna, 4 seconds per frequency) found something other
than flat noise from about 1.05 to 2.55 GHz. The signals described above as visible or received lie between 1.7 and
2.5 GHz. Noise above the flat level does not prove that signals can be received there.

These limits do not agree with the test mentioned under B3, in which the ESP32 received up to 2850 MHz and nothing
was received at 1500–1800 MHz. The reason is unknown.

## Recorded figures

![Waterfalls of the 10 patrolled bands with operator markers](images/wall-markers.svg)

Waterfalls of the 10 patrolled bands, drawn on 2026-12-26 from recorded data at the preset gains, with Japanese
allocation markers. In each panel, frequency runs across and recorded rows run down (the numbers count rows, not time);
dark blue is weak and red is strong. Colour in a panel does not by itself prove a real signal, because spurs and copies
are recorded too. The script that drew this figure is not in the repository.

![Recorded spectrum of the LTE B1 downlink](images/lte-b1-spectrum-markers.svg)

LTE B1 downlink spectrum from recorded rows at gain 35. The two lines are the median and the 90th percentile (p90: 90%
of rows were at or below this level). The notch marked at 2130–2135 MHz is the range reserved for satellite service.
The script that drew this figure is not in the repository.

## Wi-Fi traffic correlation

To check that the numbers mean something, a PC sent data over Wi-Fi (upload, access point on ch11) while ESPectra
measured. The traffic was switched on and off every second at several rates, using `tools/traffic_lockin.py` (about
10 minutes).

Two ways of receiving were compared: `look`, with the modified firmware (the chip computes the spectrum of each
snapshot), and `cap`, with the unmodified ESP-SDR firmware (raw samples are sent to the PC). **The `look` figures were
measured with one capture per snapshot (equivalent to `--dwell 1`).** Here `--dwell` is the number of back-to-back
captures merged into one snapshot, not a time.

| | `cap` (unmodified firmware) | `look` |
|---|---|---|
| Snapshots per second | 20 | 321 |
| Correlation of ch11 utilization with traffic (r) | +0.94 | +0.97 |
| Slope (utilization points per Mbit/s) | 1.49 | 1.24 |
| Standard error of the mean of 8 on/off cycles | 4.4 points | 2.0 points |
| ch11 with no traffic | 2% | 20% |
| ch1 (control, not overlapping) | no change | no change |

r is 1 when two quantities rise and fall exactly together. The two runs were made at different times with different
surrounding traffic. The lower slope of `look` is probably because ch11 was already 20% busy without the test traffic.

The current default with the modified firmware is 4 captures per snapshot, and the tool has no option to change this,
so your figures will not be directly comparable with the `look` column.

Other checks:

- **Direction:** ch11 rises with both upload and download. It also rises with multicast data (sent to a group, so nobody replies)
  from a wired computer, which only the access point transmits over the air (measured with `cap`).
- **Copies:** at 40 MS/s (million samples per second) with the receive filter fully open, strong transmissions also
  appeared one sample rate away: ch11 traffic showed up 40 MHz lower, and 62% of the snapshots there counted as busy.
  Using 80 MS/s with a 50 MHz filter removed it.
- **Line at 2440 MHz:** it did not move when the tuning changed and never stopped, so it is assumed to leak from the
  board (61 times its 40 MHz crystal) and is left out of occupancy. This was not confirmed, for example by removing the
  antenna.
- **Time covered:** with `--dwell` 1, 4 and 16 the receiver covers 0.11%, 0.41% and 0.82% of real time. The snapshot
  rate stays about the same up to 4 (about 320–340 per second) and drops to about 160 at 16
  ([How it works](algorithm.md)).
- The occupancy values have not been compared with a calibrated instrument, and dB values are not calibrated.

## Repeating the measurements

The four traffic scripts in [`tools/`](https://github.com/kototoibashi/espectra/tree/master/tools) work on
**Windows only** and measure 2.4 GHz only.

### Before you start

- A PC with Python 3.10 or later, connected to a 2.4 GHz Wi-Fi access point.
- The ESP32 connected by USB. The modified firmware gives `look`; with unmodified ESP-SDR the scripts use `cap`
  ([Firmware](https://github.com/kototoibashi/espectra/blob/master/firmware/README.md)).
- ESPectra and any other program using the serial port must be closed.
- Install the packages, from the repository folder:

  ```powershell
  pip install -r requirements.txt matplotlib
  ```

- Find your values. `Get-NetIPConfiguration` shows the Wi-Fi adapter's `InterfaceIndex` (`--ifindex`), `IPv4Address`
  (`--source`) and `IPv4DefaultGateway` (`--gateway`). `netsh wlan show interfaces` shows the access point's channel
  (`--channel`).

### Cautions

- The scripts put real traffic on your network. Run them only on a network you are allowed to load.
- They use radio time that other users of the same channel, including neighbours, would otherwise have. Keep runs short
  and rates low.
- `direction_test.py` also downloads data from a third-party speed test server (speed.cloudflare.com) and discards it.
  This counts against any data cap on your connection.

### Scripts

| Script | What it does | Time | Data (default settings) |
|---|---|---|---|
| `quick_check.py` | No traffic, then 30 Mbit/s upload: does the access point's channel rise? | about 20 s | about 38 MB up |
| `traffic_correlation.py` | Steps through 0, 10 and 30 Mbit/s and computes the correlation | about 3 min | about 300 MB up |
| `traffic_lockin.py` | Switches upload on and off every second and compares with the quiet seconds on both sides | about 5 min; about 10 min with `--repeats 4` | about 230 MB up; about 460 MB with `--repeats 4` |
| `direction_test.py` | Alternates quiet, upload and download | about 3 min (about 4 min with the `cast` phase described below) | about 150 MB up and 150 MB down |

Replace the port and addresses below with yours.

```powershell
python tools/quick_check.py --port COM3 --source 192.0.2.10 --ifindex 12 --gateway 192.0.2.1 --channel 11
python tools/traffic_correlation.py --port COM3 --source 192.0.2.10 --ifindex 12 --gateway 192.0.2.1 --channel 11
python tools/traffic_lockin.py --port COM3 --source 192.0.2.10 --ifindex 12 --gateway 192.0.2.1 --channel 11 --repeats 4
python tools/direction_test.py --port COM3 --source 192.0.2.10 --ifindex 12 --gateway 192.0.2.1 --channel 11
```

In a download, the PC still sends acknowledgements. To see only the access point transmitting, add a multicast phase
sent from a wired interface connected to the same network:

```powershell
python tools/direction_test.py --port COM3 --source 192.0.2.10 --ifindex 12 --gateway 192.0.2.1 --channel 11 --pattern up down cast --wired-source 192.0.2.20 --cast-mbps 2
```

`quick_check.py` prints its result. The other three also save a graph (PNG) and tables (CSV, and for two of them the raw
data as NPZ) in a `measurements` folder under the current folder. A good result is that the access point's channel, and
the channels overlapping it, rise with traffic while a non-overlapping channel does not.

### Known issues

- `direction_test.py` expects the Wi-Fi adapter to be named exactly `Wi-Fi`. With another name it fails after the
  measurement: the files are saved, but the summary on screen is lost.

## Choosing the gain

Too little gain misses weak signals. Too much raises the noise floor or clips (cuts off) strong signals, and occupancy
stops meaning anything.

| Band | Preset gain | Gains used by the default patrol | Screen correction, dB per gain step |
|---|---|---|---|
| 2.4 GHz | 20 | 10, 20, 30 | 0.95 |
| DECT | 25 | 15, 25, 35 | 0.67 |
| LTE B1 downlink | 35 | 25, 35, 45 | 0.52 below the preset, 0.82 above |
| LTE B1 uplink | 40 | 30, 40, 50 | 0.8 (provisional) |
| LTE B3 downlink | 35 | 25, 35, 45 | 0.42 below the preset, 0.80 above |
| LTE B3 uplink | 40 | 30, 40, 50 | 0.67 |
| LTE B40 | 40 | not patrolled | 0.8 (provisional) |
| LTE B41 | 40 | 30, 40, 50 | 0.77 |
| LTE B8 downlink and uplink, B42 | 50 | 40, 50, 55 | 0.8 (provisional) |

The default patrol switches between its three gains every second and records each separately. The last column is what
the screen subtracts so that the three look alike; it does not change recorded data.

Practical notes:

- Presets were chosen from recordings at this one location. At 2.4 GHz occupancy rose sharply at 30; DECT stayed level
  from 15 to 35; B1 and B3 downlink channels saturated at 40, and empty channels jumped at 50; B1 uplink at 55 was
  dominated by spurs.
- The presets for B41, B8 and B42 are placeholders: no structured signal was found there to tune them by.
- On B3 downlink in the night sweep, the noise floor rose by 3.5 dB from gain 20 to 40, by 14 dB from 40 to 60 and by
  21 dB from 60 to 81. From 60 upward the receiver was overloaded (compression) and the maximum stopped
  at +1.7 dBFS.
- At 2.4 GHz, gain 40 clipped on a nearby transmitter. `look` cannot detect clipping; check with `--mode cap`.
- Your surroundings differ, so compare a few gains on your own bands before relying on long records.
  `--gain` on the command line sets the starting band's gain only when the patrol is off (`--rr-dwell 0`); see
  [Usage](usage.md).
