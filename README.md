# ESPectra

[日本語](README.ja.md) · [Documentation](https://kototoibashi.github.io/espectra/) · [GitHub repository](https://github.com/kototoibashi/espectra)

ESP32ボード1枚でWi-Fi・DECT・LTEなどの電波の混み具合を長期記録し、ブラウザで見るツールである。
どの周波数が、いつ、どれくらい使われているかを数か月単位で残せる。

ESPectra turns one ESP32 board and a PC into a logger of how busy the radio
spectrum around you is, viewed in a web browser. Besides the 2.4 GHz band used
by Wi-Fi and Bluetooth, it can receive cordless phones (DECT) and some mobile
phone (LTE) bands, and it keeps **which frequencies are in use, when, and how
much** for months. It only measures signal strength; it does not decode anything.

> **ESPectra is built on [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by
> [ESPARGOS](https://github.com/ESPARGOS).** ESP-SDR is what makes an ESP32
> usable as a radio receiver. ESPectra adds one command to that firmware (the program on the board) and does
> the detection, recording and display on the PC.

![Main page: spectrum, occupancy and waterfall of the 2.4 GHz band](docs/images/ui-main.png)

The main page on the 2.4 GHz band (the web UI is in Japanese). From top to
bottom:

- **Spectrum**: signal strength at each frequency
- **Occupancy**: the share of time a signal was present at each frequency
- **Waterfall**: how strength changes over time (frequency across, time down,
  brighter is stronger)

## What you can do

- **Watch the spectrum live** in the browser.
- **Record many bands with one board.** The ESP32 can only receive part of the
  spectrum at a time, so by default ESPectra cycles through 10 bands, 60 seconds
  each, and records what it sees (the **automatic patrol**). You can also stay on
  one band from the web page.
- **Look back over months.** Per-minute utilization is kept for 400 days by
  default, and a history page shows at what time of day each band gets busy.

![All-bands waterfall page](docs/images/ui-wall.jpg)

The all-bands page: the recent waterfall of every band side by side.

![LTE Band 1 downlink power spectrum with carrier allocations](docs/images/lte-b1-spectrum-markers.svg)

LTE Band 1 downlink (2110-2170 MHz) recorded at the observation site, with
Japanese carrier allocations. The notch at 2130-2135 MHz is the satellite-direct
(NTN) reserve in docomo's allocation.

## How it works

```mermaid
flowchart LR
  A["ESP32<br/>receives for a very short moment<br/>and turns it into strength per frequency"] -- "USB serial" --> B["PC (Python)<br/>decides whether a signal was there,<br/>summarizes and records"] --> C["Browser"]
```

The ESP32 cannot receive continuously. Instead it takes hundreds of short
snapshots a second, and **occupancy** is the share of snapshots that had a
signal. See [How it works](docs/algorithm.md).

## What it can receive

Results from one board at one location in Japan. Other boards and places may
differ.

| Band | Used by | MHz | Status |
|---|---|---|---|
| 2.4 GHz | Wi-Fi, Bluetooth, microwave ovens | 2400–2483.5 | Received (follows traffic generated from a PC) |
| DECT | Cordless phones | 1894–1906 | Received (estimated to be about 7.5 dB less sensitive than at 2.4 GHz) |
| LTE B1 downlink | Mobile tower → phone | 2110–2170 | Received |
| LTE B3 downlink / uplink | Tower → phone / phone → tower | 1805–1880 / 1710–1785 | Signals are visible; whether the displayed frequencies are correct is unverified |
| LTE B41 | Mobile (both directions on one frequency) | 2496–2690 | Partly; what appears in the lower part is likely 2.4 GHz signals showing up at the wrong frequency |
| LTE B1 uplink | Phone → tower | 1920–1980 | No signal confirmed |
| LTE B8, B42 | Mobile (900 MHz, 3.5 GHz) | 880–960, 3400–3600 | Not received |
| 920 MHz, 5 GHz | IoT devices, Wi-Fi | — | Not received by the original ESP32 (we would like to cover 5 GHz later with newer chips, which are not supported yet) |

Mobile **uplink** (phone → tower) is harder to see than downlink: a phone
transmits with much less power than a tower, only while it is sending, and only
in part of the band. Still, on the B1 and B3 uplinks there is a good chance that
uploading from a phone close to the board makes it visible (this has not been
tested yet, and the B3 frequencies themselves are unverified).

The following uses **could not be checked because of the observation site**
(frequencies are Japanese allocations).

| Use | MHz | Band in the UI | Chance of receiving it |
|---|---|---|---|
| Private PHS | 1893.5–1906.1 | DECT | High (DECT in the same range is received) |
| Private BWA (AXGP) | 2575–2595 | LTE B41 | Unknown (slightly above the roughly 2.55 GHz where anything but noise appeared) |
| TV relay links (FPU), 2.3 GHz | 2330–2370 | LTE B40 (select manually) | Unknown (also assigned to mobile phones, so the two must be told apart) |
| TV relay links (FPU), 1.2 GHz | 1240–1300 | Wideband scan only | Low |

B8 and B42 are not received but are currently still part of the default patrol
(you can remove them). Evidence and figures:
[What can be received](docs/measurements.md).

## What you need

- **A development board with the original ESP32** and a USB cable. Only the
  original ESP32 is supported today; ESP32-S2, S3, C3, C6 and others are not
  supported yet. We would like to support newer chips that can receive 5 GHz
  (such as ESP32-C5) in the future. Tested with one kind of board:
  ESP32-D0WDQ6 with a CP2102 USB-serial chip.
- **A PC with Python 3.10 or later.**
- **A firmware build environment** (git and Espressif's ESP-IDF). No prebuilt
  firmware is distributed.
- For long-term recording, a PC that can stay on and a few GB of disk space.

## Try it without a board

```sh
git clone https://github.com/kototoibashi/espectra.git
cd espectra
pip install -r requirements.txt
python -m ismviz --sim --rr-dwell 0
```

Open <http://127.0.0.1:8765/> to see simulated signals. `--sim` replaces the
board with a simulator, and `--rr-dwell 0` turns the automatic patrol off (the
simulator only has signals at 2.4 and 5 GHz, so most patrolled bands would show
noise). `ismviz` is the name of the PC program.

## Run with a board

1. Flash the modified firmware: see [Firmware](firmware/README.md).
   **This erases whatever is on the board**, so back it up first if you need it.
2. Start the program on the PC:

   ```sh
   python -m ismviz --port COM3          # Windows example
   python -m ismviz --port /dev/ttyUSB0  # Linux example
   ```

3. Open <http://127.0.0.1:8765/>.

The firmware is [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) with one added
command, `LOOK`, which sends each momentary frequency snapshot to the PC without
averaging. The PC program also works with unmodified ESP-SDR, but observes far
less often (about 20 times a second instead of about 320).

## Placement: keep transmitters away

Anything transmitting nearby shows up strongly and hides the surrounding signals
you want to observe. Keep transmitters as far from the board as you can.

- **Watch out in particular for the radios of the PC that reads the data over
  USB.**
- **Turn Bluetooth off** (it uses 2.4 GHz), and do not use Bluetooth mice or
  keyboards.
- For WLAN (Wi-Fi) and WWAN (built-in mobile data modem), we recommend one of
  the following:
  - Turn both off.
  - Use airplane mode (check that Bluetooth did not stay on).
  - If it needs Wi-Fi, lock it to 5 GHz. The original ESP32 cannot receive
    5 GHz, so that traffic stays out of the observation (use wired Ethernet if
    you later observe 5 GHz). Keep WWAN off in this case too: its transmissions
    show up directly in the mobile uplink bands.
- A USB extension cable lets you move the board away from the PC.
- Keep phones, Wi-Fi routers, and USB 3.0 devices and cables (a source of
  2.4 GHz noise) away too.

## The web pages

The web UI is **Japanese only**. A [list of button labels](docs/usage.md#button-labels)
is in the usage guide.

| Page | Contents |
|---|---|
| `/` | One band, live |
| `/wall.html` | Waterfalls of all bands side by side |
| `/history.html` | Recorded utilization over time and by time of day |

At startup the patrol is running and the page shows 「指揮権: Logger」.
指揮権 ("control") is the right to change the band and receiver gain, and
"Logger" is the part of the program that patrols and records. Press
「指揮権を取る」 (take control) to stay on a band. Press 「Loggerへ返還」
(return to Logger), or do nothing for 10 minutes, to resume the patrol.

See [Usage](docs/usage.md) for the rest.

## Before you use it

- **There is no authentication.** By default the page is reachable only from the
  PC running ESPectra. With `--bind 0.0.0.0` it is exposed to the network, and
  anyone who can connect can watch, change settings and download the recordings.
  Use it only on a network you trust, and never expose it to the internet
  ([details](docs/usage.md#exposing-it-to-a-network)).
- **Numbers are estimates.** dB values are uncalibrated, and occupancy is
  estimated by sampling: the board receives only about 0.4% of the time, and
  during the automatic patrol each band gets only about a tenth of that.
- While this firmware runs, the board cannot be used for Wi-Fi or Bluetooth.
- Laws on receiving and recording radio signals differ between countries; check
  yours. The mobile operator frequency allocations shown on screen are Japanese.

## Documentation

| Document | Contents |
|---|---|
| [Usage](docs/usage.md) | Web pages, patrol settings, command-line options, troubleshooting |
| [What can be received](docs/measurements.md) | Verdict per band, Wi-Fi traffic correlation, measurement tools |
| [How it works](docs/algorithm.md) | How occupancy is estimated, the `LOOK` command, limits |
| [Recorded data and HTTP API](docs/recording.md) | Files written, formats, how to read them |
| [Firmware](firmware/README.md) | Build, back up, flash |
| [Band survey log (2026-12-25 to 27)](docs/band-survey-2026-12-25.md) | Chronological notes from the investigation |

## Development

```sh
python -m unittest tests.test_ismviz
```

| Path | Contents |
|---|---|
| `ismviz/espsdr.py` | Serial communication with the board |
| `ismviz/analyzer.py` | Tuning plan, noise floor, occupancy |
| `ismviz/server.py`, `ismviz/static/` | Receive loop, web server, web pages |
| `ismviz/recorder.py`, `ismviz/static_export.py`, `ismviz/waterfall_log.py` | Recording and export |
| `ismviz/sim.py` | Simulator |
| `tools/` | Measurement scripts, firmware build and tweaks |
| `firmware/look/` | `LOOK` command patch and build settings |
| `firmware/manifest.json` | Hashes of the published ESP-SDR firmware |

## Related projects

As surveyed in December 2026.

| Project | Target | Notes |
|---|---|---|
| [ESPARGOS/esp-web-sdr](https://github.com/ESPARGOS/esp-web-sdr) | ESP32 and many others | Official ESP-SDR browser viewer |
| [SLIIV/esp32-spectrum-analyzer](https://github.com/SLIIV/esp32-spectrum-analyzer) | Original ESP32 | Python viewer, no occupancy statistics |
| [ji10me/ESP32_C5_Wifi_spectrum_analyzer](https://github.com/ji10me/ESP32_C5_Wifi_spectrum_analyzer) | ESP32-C5 | 2.4/5 GHz sweep with per-channel detection rate |
| [dieron/esp-sdr-cyd-c5](https://github.com/dieron/esp-sdr-cyd-c5) | ESP32-C5 with touch screen | Standalone, shows channel airtime |

## License

The whole project, including `ismviz/`, `tools/` and
`firmware/look/look.patch`, is distributed under **GPL-3.0-or-later**; see
[LICENSE](LICENSE).

The firmware is a modified version of
[ESP-SDR](https://github.com/ESPARGOS/esp-sdr) (GPL-3.0-or-later); its source is
the upstream repository plus the patch in this repository. The PC program is a
separate program that talks to the firmware over a serial link.
