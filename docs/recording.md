---
title: Recorded data and HTTP API
---

# Recorded data and HTTP API

[日本語](jp/recording.md) · [Documentation index](index.md)

ESPectra keeps what it measures in files on the PC it runs on, so that you can
look back later or analyse the numbers with your own tools. This page says which
files are written, how long they are kept, how to read them, and how a script can
talk to the running program. For the web pages and command-line options, see
[Usage](usage.md).

## Words used on this page

| Word | Meaning |
|---|---|
| snapshot | One very short reception. The program takes many of them |
| band | A range of frequencies handled together, such as 2.4 GHz. Each has a short name (`2g4`, `dect`, `lte_b1`, ...) |
| channel | A slice of a band that is rated separately: a Wi-Fi channel, a cordless phone (DECT) carrier, or a fixed block of a mobile (LTE) band |
| channel utilization | The share of snapshots in which a signal was present on a channel, from 0 to 1 |
| cell | A 0.5 MHz wide step of the frequency axis |
| gain | How much the receiver amplifies. It is a step number of the chip, not a value in dB |
| dBFS | A level in decibels relative to the largest value the receiver can represent. It is uncalibrated, not an absolute power |
| waterfall | A picture of strength over time. Each line of it is a **row**: one level per cell |
| automatic patrol | Cycling through bands one after another and recording each |
| control (指揮権) | The right to change the band, gain and other receiver settings |
| Logger | The part of the program that runs the patrol and records. It holds control at startup |
| wideband scan | A sweep over 900–3600 MHz that the patrol makes about once an hour |
| JST | Japan Standard Time (UTC+9) |
| epoch seconds | Seconds since 1970-01-01 00:00 UTC |

## What is written, and where

Paths are relative to **the folder you start the program from**.

| Default path | Contents | Change with |
|---|---|---|
| `ismviz-history.db` (plus `-wal` and `-shm` files while running) | Channel utilization, summarized per minute (SQLite database) | `--db` |
| `history/` (next to the database) | The same numbers as one file per day, read by the history page | `--history-dir` |
| `data/waterfall/` | Waterfall rows: signal levels of the band being received, about one row a second | `--waterfall-dir`, `--no-waterfall` |
| none | Optional CSV of channel utilization, one line a second | `--log FILE` |
| `data/markers.json` | Definitions of the labels drawn over the charts. Written when someone saves them | `--markers` |

The program also *reads* the patrol settings from `data/patrol.json` if you
create it ([Patrol settings file](usage.md#patrol-settings-file)).

Only signal strength and figures derived from it are recorded. Nothing is decoded,
so no communication content is stored. The per-frequency occupancy chart of the
main page is not saved either; the database holds figures per channel.

**To record nothing:**

```sh
python -m ismviz --port COM3 --db= --no-waterfall
```

`--db=` turns off the database and the history files. Write it as shown: Windows
PowerShell 5.1 drops an empty `""` argument.

**With the simulator** (`--sim`), the database, history files and waterfall are
off unless you give `--db` or `--waterfall-dir`. Simulated data carries no mark
saying so, so always give it its own files:

```sh
python -m ismviz --sim --rr-dwell 0 --db data/sim/sim.db --waterfall-dir data/sim/waterfall
```

## How long it is kept, and how much space it takes

| Data | Kept by default | Option |
|---|---|---|
| Database rows | 400 days. Older rows are deleted once a day while recording | `--retention-days` (0 keeps everything) |
| History files | 400 days | `--retention-days` |
| Waterfall, full detail | The last 15 days, today included. Then converted to summaries | `--waterfall-lossless-days` |
| Waterfall, summaries | Until the data is 400 days old | `--retention-days` |

`--waterfall-lossless-days 0` turns the conversion off; full-detail files are then
never deleted, because `--retention-days` removes only summary files. The `--log`
CSV is never deleted.

**Disk use (estimate, not a limit).** Deletion is by age only. What you need
depends on the patrol settings and on how busy the air is.

| Data | Per day | Total after 400 days |
|---|---|---|
| Database | about 3 MB | about 1.2 GB |
| History files | about 0.3 MB | about 0.1 GB |
| Waterfall, full detail (15 days) | about 7 MB | about 0.1 GB |
| Waterfall, summaries | about 2 MB | about 0.8 GB |
| **All** | | **about 2 GB** |

The database and history figures come from one artificial day of the built-in
patrol, filled with random values and written by the program's own recording
code. The full-detail waterfall figure is the author's measurement (about 0.3 MB
an hour); its conditions are not documented. The summary figure is the author's
expectation and has not been measured.

Day files (history and waterfall) are split at midnight **JST**, whatever the time
zone of your PC.

## When data reaches the disk, and how to stop the program

Writes are batched:

| Data | Written |
|---|---|
| Database | Every 10 minutes |
| History files | At startup and every 10 minutes |
| Waterfall | Every 10 minutes, or sooner when about 2 MB of rows are waiting |
| `--log` CSV | Every second |

So the files on disk, the history page and the part of the on-screen waterfalls
filled from the recording can lag by up to about 10 minutes.

**Stop the program with Ctrl+C** in its terminal. It then writes everything that
is waiting in memory to the database and the waterfall files. The history files
are not rewritten on exit; they catch up at the next start.

Closing the terminal window, killing the process, a power cut, or a stop by
SIGTERM (the usual signal of `systemctl stop` or `docker stop`) can lose up to
about 10 minutes of records. If you run it as a service, have it stopped with
SIGINT (for systemd, `KillSignal=SIGINT`; not tested).

## Band names and channels

These names are used in the database, the files, the command-line tool and the
HTTP API.

| `band` | What it is | MHz | `channel` values | Cells in a waterfall row |
|---|---|---|---|---|
| `2g4` | Wi-Fi / Bluetooth 2.4 GHz | 2400–2483.5 | 1–13 (Wi-Fi channel) | 167 |
| `5g` | Wi-Fi 5 GHz (not on the original ESP32) | 5170–5835 | 36–165 (Wi-Fi channel) | 1330 |
| `dect` | Cordless phones | 1893.65–1906.35 | 0–6 (carrier number; centre = 1895.616 + 1.728 × number MHz) | 25 |
| `lte_b40` | LTE band 40 | 2300–2400 | 2305–2395 | 200 |
| `lte_b41` | LTE band 41 | 2496–2690 | 2501–2681 | 388 |
| `lte_b1` | LTE band 1 downlink (tower to phone) | 2110–2170 | 2115–2165 | 120 |
| `lte_b1_ul` | LTE band 1 uplink (phone to tower) | 1920–1980 | 1925–1975 | 120 |
| `lte_b3` | LTE band 3 downlink | 1805–1880 | 1810–1870 | 150 |
| `lte_b3_ul` | LTE band 3 uplink | 1710–1785 | 1715–1775 | 150 |
| `lte_b8` | LTE band 8 downlink | 925–960 | 930–950 | 70 |
| `lte_b8_ul` | LTE band 8 uplink | 880–915 | 885–905 | 70 |
| `lte_b42` | LTE band 42 | 3400–3600 | 3410–3590 | 400 |

For the LTE bands, `channel` is the centre frequency in MHz of a fixed block,
10 MHz wide (20 MHz for `lte_b42`), counted from the lower edge of the band. These
blocks are not the operators' real carriers, and a remainder smaller than one
block at the top of a band is not rated.

A band being listed does not mean it can be received: see
[What can be received](measurements.md).

## Per-minute utilization (SQLite database)

One table, one row per band, minute, channel and gain:

```sql
CREATE TABLE minute_channel (
  band TEXT NOT NULL, ts INTEGER NOT NULL, channel INTEGER NOT NULL,
  gain INTEGER NOT NULL DEFAULT -1,
  n INTEGER NOT NULL, util_sum REAL NOT NULL, util_max REAL NOT NULL,
  PRIMARY KEY (band, ts, channel, gain)
) WITHOUT ROWID
```

| Column | Meaning |
|---|---|
| `band`, `channel` | See the table above |
| `ts` | Start of the minute, epoch seconds |
| `gain` | Gain used. -1 means automatic gain control (`--gain auto`) or unknown |
| `n` | Number of samples in the minute |
| `util_sum` | Sum of the samples. **Mean utilization = `util_sum / n`** |
| `util_max` | Largest sample |

A **sample** is the channel utilization over about one second. A channel counts as
busy in a snapshot when at least 1 MHz of it (two cells) is above the threshold,
which is the noise floor (the level with nothing transmitting) plus a margin of
8 dB by default. How this is estimated is described in
[How it works](algorithm.md).

During a patrol visit the built-in settings change the gain every second (**gain
interleaving**). Each one-second stretch at a gain then gives one sample, stored
under that gain.

Left out of the database: the first 3 seconds after a band change, the first
0.5 seconds after a gain change, the wideband scan, and times when the board is
not connected. Times when someone holds control are recorded,
for the band they chose.

Example: the latest records of Wi-Fi channel 11. Save this as `query.py` in the
folder that holds the database and run `python query.py`.

```python
import sqlite3

db = sqlite3.connect("file:ismviz-history.db?mode=ro", uri=True)  # read only
rows = db.execute(
    "SELECT datetime(ts, 'unixepoch', '+9 hours'), gain,"
    "       round(100 * util_sum / n, 1), round(100 * util_max, 1), n"
    "  FROM minute_channel"
    " WHERE band = '2g4' AND channel = 11"
    " ORDER BY ts DESC, gain LIMIT 6")
for time_jst, gain, mean, peak, n in rows:
    print(time_jst, "gain", gain, "mean %", mean, "max %", peak, "samples", n)
```

The database can be read while the program runs. To copy it as a backup, stop the
program first.

## History files

The history page does not query the database. The program writes plain files that
the browser downloads and totals itself.

- `history/YYYY-MM-DD.json.gz`: one gzip-compressed JSON file per day (JST).
  Today's and yesterday's are rewritten every 10 minutes; missing days are filled
  in at startup.
- `history/index.json`:
  `{"v": 1, "generated_at": ..., "first": ..., "last": ..., "days": ["YYYY-MM-DD", ...]}`,
  where `first` and `last` are the oldest and newest recorded minute in epoch
  seconds (`null` while nothing is recorded).

A day file is `{"v": 1, "day": "YYYY-MM-DD", "series": [...]}`. Each series is

```text
[band, gain, channel, t0, [dt, ...], [n, ...], [mean_e4, ...], [max_e4, ...]]
```

The four lists have one entry per recorded minute. `t0` is the first minute in
epoch seconds, `dt` the seconds since the previous entry (the first is 0), `n` the
number of samples, and `mean_e4` / `max_e4` the mean and maximum utilization
multiplied by 10000.

```python
import gzip
import json

with gzip.open("history/2026-12-27.json.gz", "rt") as handle:  # a day you have
    day = json.load(handle)
for band, gain, channel, t0, dt, n, mean_e4, max_e4 in day["series"]:
    ts = t0
    for step, mean in zip(dt, mean_e4):
        ts += step
        print(band, gain, channel, ts, mean / 10000)
```

The history page shows only the 10 bands of the built-in patrol (not `lte_b40` or
`5g`).

## Getting CSV

| Source | File | Columns |
|---|---|---|
| History page, button 「記録CSV」 (record CSV) | `ism_history.csv` | `epoch,time_local,util_ch<n>,...`: mean utilization (0–1) of the selected band and gain, one line per point of the graph (1 min, 5 min, 30 min or 2 h, depending on the period shown). `time_local` is actually UTC |
| `--log FILE` | the file you name | `time,ch<n>,...`: utilization (0–1) of the band given by `--band` (default `2g4`), one line a second **only while that band is being received**. PC local time without a time zone. Includes the unsettled seconds that the database leaves out |
| `waterfall_log dump` (below) | standard output | Signal levels per cell |
| Main page, button 「CSV」 | `ism_occupancy.csv` | `freq_mhz,occupancy,avg_db,max_db,floor_db`: what is on the screen now, not the recording |

`<n>` is the `channel` value from the band table.

## Waterfall files (.wfl)

These keep signal levels, so you can redraw a past waterfall or apply a different
threshold later. The web pages also use them to fill in the recent past when they
open.

### What one row contains

About once a second (less often for very wide bands such as `lte_b42`, where one
pass over the band takes longer) the program stores the latest level in each cell
of the band being received, as raw dBFS (without the gain correction applied on
screen), with its time, band and gain.

- A row is **not the peak over the whole second**. It holds the peak of the latest
  sweep (one pass over all tuning steps of the band), so short transmissions
  earlier in that second can be missing.
- A cell is "not observed" (NaN) when there is no reception of it in the
  statistics window (30 s by default). Otherwise a cell may repeat the value of an
  earlier sweep, which matters for wide bands received in several tuning steps.
- The moments just after a band or gain change, which the database leaves out, are
  included.
- Rows are also written while someone holds control.

The wideband scan is stored as band `survey`. Its rows span the whole scan range
(900–3600 MHz by default, 5400 cells), of which only the 17 MHz being received is
filled. One scan takes about 5.3 minutes, so there are up to about 318 such rows
an hour. No web page shows them; read them with the tool below.

### Full detail and summaries

Files are named `YYYY-MM-DD.lossless.wfl` or `YYYY-MM-DD.lossy.wfl` (JST date).

| File | Rows | Level step and range |
|---|---|---|
| lossless (full detail) | `now`: about one a second | 0.25 dB, -100.00 to +27.75 dBFS |
| lossy (summaries) | `avg10`: mean power over 10 s. `maxmin`: the highest value of each cell over 1 minute (despite the name, only the maximum). Both separately for each band and gain; the time is the start of the interval | 1 dB, -100 to +27 dBFS |

A value outside the range is stored as the nearest end, so -100 can mean "-100 or
lower".

"Lossless" means that nothing further is lost after rounding to 0.25 dB. Files
older than the last 15 days are converted at startup and when the date changes
(JST) while recording. The new file is completely written before the original is
deleted. Reception pauses while a file is converted.

The files do not store a frequency axis. The centre of cell `i` (counting from 0)
is:

```text
lower edge of the band + 0.25 + 0.5 × i   (MHz)
```

For `survey` rows the lower edge is that of the `scan` entry in the patrol
settings (900 by default). It is not stored in the file, so note it down if you
change the scan range.

### Binary format

A file is a sequence of blocks, appended one after another. All header integers
are big-endian.

| Offset | Size | Contents |
|---|---|---|
| 0 | 4 | The letters `WFB1` |
| 4 | 1 | 0 = lossless, 1 = lossy |
| 5 | 4 | Length of the payload |
| 9 | 4 | CRC32 of the payload as stored (compressed) |
| 13 | length | Payload, zlib-compressed |

The decompressed payload is the number of records (uvarint), then the records.
Each record is:

| Field | Type | Contents |
|---|---|---|
| time | svarint | Milliseconds since 1970-01-01 UTC: absolute in the first record of a block, afterwards the difference from the previous record |
| band | uvarint | 0 `2g4`, 1 `5g`, 2 `dect`, 3 `lte_b40`, 4 `lte_b41`, 5 `lte_b1`, 6 `lte_b1_ul`, 7 `lte_b3`, 8 `lte_b3_ul`, 9 `lte_b8`, 10 `lte_b8_ul`, 11 `lte_b42`, 12 `survey` |
| gain | svarint | Gain; -1 = automatic or unknown |
| kind | uvarint | 0 `now`, 1 `avg10`, 2 `maxmin` |
| cells | uvarint | Number of cells `n` |
| flags | 1 byte | bit value 1: a validity bitmap follows. 2: the values are differences |
| bitmap | (n+7)/8 bytes, rounded down | Only with flag 1. Least significant bit first; 1 = observed |
| values | n × svarint | Level = value × step (0.25 or 1 dB). With flag 2, add each to the value in the last earlier record **of the same block** with the same band, gain, kind and cell count |

A uvarint is the LEB128 encoding: 7 bits per byte, lowest first, with the top bit
set on every byte except the last. An svarint is a signed number mapped to 0, -1,
1, -2, ... → 0, 1, 2, 3, ... and then written as a uvarint. Ignore the values of
cells marked as not observed as measurements, but keep them: later records may
add their differences to them.

New band numbers are only ever added at the end.

## Reading waterfall files: `waterfall_log`

Run it from the repository folder:

```sh
python -m ismviz.waterfall_log info
python -m ismviz.waterfall_log dump --band 2g4 --from 2026-12-27T08:00:00+09:00 --to 2026-12-27T09:00:00+09:00 --step 10 > 2g4.csv
python -m ismviz.waterfall_log dump --band survey --format json > scan.jsonl
python -m ismviz.waterfall_log --dir data/sim/waterfall info
```

`info` lists the files and counts the rows, for example:

```text
2026-12-27.lossless.wfl: 9741 bytes
rows lossless 2g4 now: 68
rows lossless dect now: 45
rows lossless survey now: 6
```

| Option | Meaning |
|---|---|
| `--dir D` | Folder to read (default `data/waterfall`). Put it **before** `info` or `dump` |
| `--from T`, `--to T` | Time range; `--to` itself is excluded. Epoch seconds, or a time such as `2026-12-27T08:00:00+09:00`. Without `+09:00` or another offset, the PC's local time is assumed |
| `--band NAME` | One band only |
| `--step S` | Keep at most one row per `S` seconds |
| `--format` | `csv` (default) or `json` (one JSON object per line) |

- CSV columns: `epoch,time_jst,band,gain,kind,mode,cells_db`. `cells_db` holds all
  cells separated by single spaces, and a cell that was not observed is an empty
  item: split with `split(" ")`, not `split()`.
- JSON keys: `ts`, `time_jst`, `band`, `gain`, `kind`, `mode`, `values_db` (`null`
  where not observed).
- `--step` thins all selected rows together, across bands, gains and kinds.
  Combine it with `--band`. Even then it keeps whichever gain comes first, and in
  summary files it can drop the `maxmin` rows.
- Windows PowerShell 5.1 saves `>` output as UTF-16. Read such a file as UTF-16
  (in Python, `open("2g4.csv", encoding="utf-16")`).
- The tool reads what is on disk, so the last 10 minutes or so may not be there
  yet. With no data it prints nothing from `info`, and only the header line from a
  CSV `dump`.

## Before comparing records

The records **do not store the settings they were made with**. Compare periods
only if these were the same, and note down the date of any change:

- threshold margin (`--margin`, or the 「しきい値」 slider)
- statistics window (`--window`, or 「集計窓」), which the noise floor is estimated
  over
- how the board receives (`--mode`; unmodified firmware takes far fewer snapshots)
- `--dwell`, the **number** of back-to-back captures merged into one snapshot (not
  seconds; the `dwell` in the patrol file and `--rr-dwell` are seconds spent on a
  band)
- sample rate (`--rate`) and the frequencies excluded from rating (`--mask`)
- board, antenna, place, and patrol settings

A threshold or window changed on the web page **stays in effect after control
returns to the Logger**, until the program is restarted.

Utilization measured at different gains is not comparable, which is why rows are
kept per gain.

## The HTTP server

### Access and security

**There is no authentication and no encryption.** By default the server listens
only on the PC itself (`127.0.0.1`). With `--bind 0.0.0.0`, anyone who can reach
the port can view the live data, download the recordings, change the settings and
overwrite the marker definitions.

The server refuses requests whose `Host` header is not `localhost`, a name ending
in `.local` or `.ts.net`, or a loopback or private IP address, with the port (if
given) equal to `--http`. This only guards against DNS rebinding, a trick in which a web page
you visit makes your browser talk to servers on your own network. It is **not
access control**. Control (指揮権) is coordination between cooperating users, not
security. Do not expose the port through port forwarding, a public tunnel,
Tailscale Funnel or a reverse proxy without adding authentication. See
[Exposing it to a network](usage.md#exposing-it-to-a-network).

### Endpoints

| Request | Returns |
|---|---|
| `GET /`, `/wall.html`, `/history.html`, `/client-config.js` | The web pages and their script |
| `GET /events` | Live data as a continuous stream |
| `POST /config` | Takes or returns control and changes receiver settings |
| `GET /api/markers`, `POST /api/markers` | Reads or replaces the marker definitions |
| `GET /data/history/index.json`, `GET /data/history/YYYY-MM-DD.json.gz` | History files |
| `GET /data/waterfall/YYYY-MM-DD.lossless.wfl` (or `.lossy.wfl`) | Waterfall files |

Nothing else under `data/` can be downloaded. The `/data/...` addresses stay the
same wherever the files are on disk. They answer 404 if that kind of recording is
off or the file does not exist, and support `ETag` and single-range requests.
There is no API for querying past data; download the files. In Windows
PowerShell, type `curl.exe` instead of `curl`.

```sh
curl -s http://127.0.0.1:8765/data/history/index.json
curl -s --compressed -o day.json http://127.0.0.1:8765/data/history/2026-12-27.json.gz
curl -s -O http://127.0.0.1:8765/data/waterfall/2026-12-27.lossless.wfl
```

## HTTP API for scripts

### Taking and returning control

The Logger holds control at startup. A script (or a person) that wants to stay on
one band takes control, works, and returns it. Control is a lease: it expires
600 seconds after the last accepted request, and the patrol then resumes.

`_client` is an identifier you choose; `_name` is what other users see; `_force`
takes control from whoever has it. In a POSIX shell (Linux, macOS, Git Bash):

```sh
# take control and switch to the cordless phone band
curl -s -X POST http://127.0.0.1:8765/config -H "Content-Type: application/json" \
  -d '{"_client":"my-script","_name":"my script","_force":true,"band":"dect"}'
# {"controller": "my script"}

# keep control (repeat at least every 10 minutes)
curl -s -X POST http://127.0.0.1:8765/config -H "Content-Type: application/json" \
  -d '{"_client":"my-script","_name":"my script","activity":true}'
# {"controller": "my script"}

# return control to the Logger
curl -s -X POST http://127.0.0.1:8765/config -H "Content-Type: application/json" \
  -d '{"_client":"my-script","_release":true}'
# {"controller": "Logger (\u5de1\u56de\u8a18\u9332)"}
```

The last reply is the Logger's name, "Logger (巡回記録)" (patrol recording), with
the Japanese characters escaped. In Windows PowerShell, where `curl` usually means
something else:

```powershell
$url = "http://127.0.0.1:8765/config"
Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" `
  -Body '{"_client":"my-script","_name":"my script","_force":true,"band":"dect"}'
Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" `
  -Body '{"_client":"my-script","_release":true}'
```

- Send `_name` with every request except the release; without it your name becomes
  `viewer`.
- A reply means the request was accepted; the change is applied a moment later.
  Check `/events` to see the result, or an error from the board.
- After the release, the Logger stays on the current band for that band's visit
  time and then continues the patrol. If the patrol does not include that band
  (`lte_b40`, for example), it goes back to the band it last patrolled.
- While you hold control, other bands are not recorded and no wideband scan runs.
  Your band is recorded as usual.
- Name a `band` when you take control. Otherwise the receiver stays where it
  happens to be, which during a wideband scan is one slice of the scan (see
  [Known issues](#known-issues)).

### `POST /config`

The body is a JSON object of at most 4096 bytes, and the `Content-Type` header
must be exactly `application/json`.

| Key | Value | Effect |
|---|---|---|
| `_client` | string | Who you are |
| `_name` | string (first 40 characters used) | Name shown to others |
| `_force` | `true` | Take control |
| `_release` | `true` | Return control (ignored if you do not hold it) |
| `band` | band name | Switch band; applies that band's default gain |
| `gain` | number or `"auto"` | Set the gain (limited to the device's range) |
| `margin_db` | number | Threshold margin, limited to 1–40 dB |
| `window_s` | number | Statistics window, limited to 2–600 s |
| `reset` | `true` | Clear the live statistics (recordings are kept) |
| `activity` | `true` | Change nothing; only extends your control |

| Status | Meaning |
|---|---|
| 200 | Accepted. `{"controller": name}` |
| 400 | Wrong `Content-Type`, invalid JSON, unknown key or invalid value |
| 403 | `Host` header not allowed |
| 409 | You do not hold control: `{"error": ..., "controller": ..., "command": "logger" or "operator"}`. The message says another operator holds control even when it is the Logger |

With the patrol turned off (`--rr-dwell 0`) nobody needs control: requests are
accepted without `_client`, and `controller` is `null`.

### `GET /events`

This is a Server-Sent Events stream: the connection stays open and the server
sends lines of the form `data: {JSON}`, one after each pass over the band while
receiving, at most about 7 a second (`: ping` lines when there is nothing new). While it is connecting to the board or
after an error, only `status` is sent.

| Field | Contents |
|---|---|
| `status` | `state` (`connecting`, `running`, `error`), `message` (error text), `chip`, `simulated`, `looks` (number of snapshots in the statistics), ... |
| `config` | `band`, `command` (`logger`, `operator`, or `free` when the patrol is off), `controller` (`id`, `name`), `next_band`, `switch_in`, `hold_in` (seconds of control left), `gain`, `margin_db`, `window_s`, `patrol_sequence`, `survey`, ... |
| `freqs` | Cell centres in MHz |
| `occupancy`, `now_db`, `avg_db`, `max_db`, `floor_db`, `threshold_db` | One value per cell (`null` if none) |
| `channels` | `[{"n": channel, "mhz": centre, "util": utilization, "label": text}, ...]` |

`occupancy` and `util` here cover the statistics window (30 s by default), not the
one-second samples of the database. Levels are adjusted for display to the band's
default gain, and while the patrol switches gain every second, the levels,
`occupancy` and `util` merge the results of all the gains
([gain-composite display](algorithm.md#gain-composite-display)). Add
`?composite=0` to the address for the current gain only (levels still adjusted),
or `?normalize=0` for raw dBFS at the current gain.
In `config`, `dwell` is the `--dwell` count, whereas `dwell` inside
`patrol_sequence` is in seconds.

To read the state once (`python readstate.py`):

```python
import json
import urllib.request

with urllib.request.urlopen("http://127.0.0.1:8765/events", timeout=30) as stream:
    for line in stream:
        if not line.startswith(b"data: "):
            continue
        event = json.loads(line[6:])
        if "config" not in event:
            print(event["status"])          # connecting, or a device error
        else:
            config = event["config"]
            print(config["command"], config["band"], config["gain"])
            for channel in event["channels"]:
                print(" ", channel["label"], channel["util"])
        break
```

A script that only watches should not add `?client=` to the address: when a stream
opened with the identifier of the current holder closes, control is released.

### `GET` and `POST /api/markers`

Markers are the labels drawn over the charts; their format is described under
[Frequency markers](usage.md#frequency-markers). `POST` **replaces all of them**
and needs no control, so save a copy first:

```sh
curl -s -o markers-backup.json http://127.0.0.1:8765/api/markers
curl -s -X POST http://127.0.0.1:8765/api/markers -H "Content-Type: application/json" \
  --data-binary @markers-backup.json
# {"ok": true}
```

In Windows PowerShell:

```powershell
$url = "http://127.0.0.1:8765/api/markers"
Invoke-WebRequest -UseBasicParsing $url -OutFile markers-backup.json
Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" -InFile markers-backup.json
```

The body may be up to 64 KiB, with 1–32 groups. Invalid definitions get status
400.

## Known issues

| Issue | What happens / what to do |
|---|---|
| Waterfall rows can miss short transmissions | A row is the latest sweep, not the peak over the second |
| A block cut off by a crash hides what follows it | If the program died while writing, rows added to the same day's file afterwards are invisible to `waterfall_log`, and are lost when the file is converted to summaries (the web pages can still read them). Copy that `.lossless.wfl` file elsewhere before it is 15 days old if you need them |
| Taking control during a wideband scan without naming a band (also with 「指揮権を取る」) records partial rows | The receiver stays on one 17 MHz slice until a band is chosen. The waterfall rows written meanwhile are stored as `survey` but hold only that slice (34 cells, not the whole scan range) and not its position, so the frequency formula above does not apply. Skip `survey` rows whose cell count differs from the others |
| History page can miss minutes after a long stop | If the program was stopped for two days or more, the last minutes before the stop may be missing from the history page although they are in the database. Delete that day's file in `history/` and restart |
| 「記録CSV」 time column | Named `time_local`, but contains UTC |
| Blank lines in CSV from `waterfall_log` on Windows | Lines end in CR CR LF. Use `--format json`, or skip the empty lines |
| SIGTERM does not save | Up to about 10 minutes of records are lost. Stop with Ctrl+C / SIGINT |
| Threshold and window changes outlive your control | They affect what is recorded until restart |
| `--mask` with values is ignored | Nothing is excluded, not even the default 2440 MHz. Records made this way differ from the default ones |
| Control is not enforced | A request with `_force` but no `_client` changes settings even while someone else holds control. The holder's identifier is visible to every viewer in `/events`, so anyone can act in their name |
| Control is released unexpectedly | Closing any event stream opened with the holder's identifier releases it, for example when the main page is reloaded |

For problems with the web pages, see [Known issues](usage.md#known-issues) in
Usage.
