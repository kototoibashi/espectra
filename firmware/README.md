# Firmware

[日本語](README.ja.md) · [Project README](../README.md)

The **firmware** is the program that runs on the ESP32 itself. ESPectra needs it
so that the board can receive radio signals and pass the result to the PC over
USB. It is [ESP-SDR](https://github.com/ESPARGOS/esp-sdr), an open-source
firmware, with one command added: `LOOK`, which sends every **snapshot** (one
short reception) to the PC on its own, without averaging, so that the PC can
count how often each frequency is busy.

No ready-made firmware file is distributed, so you build it yourself and then
**flash** it (write it into the board's flash memory). This page takes you
through that in order. **Flashing replaces whatever is on the board.**

## What you need

- A development board with the **original ESP32** and 2 MB or more of flash, and
  a USB cable that carries data. ESP32-S2, S3, C3, C6 and other later chips are
  not supported yet (we would like to support 5 GHz-capable ones such as the
  ESP32-C5 in the future). Tested with one kind of board: ESP32-D0WDQ6 with a
  CP2102 USB-serial chip.
- A PC with git and Python 3.10 or later. If `python` is not found on Linux or
  macOS, type `python3` instead.
- **esptool** 5 or later, Espressif's tool for reading and writing the board:

  ```sh
  python -m pip install "esptool>=5"
  ```

- **ESP-IDF**, Espressif's development kit for building ESP32 programs. It is
  set up below.
- A copy of this repository.

The examples keep everything in one folder: `C:\esp` on Windows and `~/esp` on
Linux and macOS. If you use another place, change the paths to match.

```powershell
git clone https://github.com/kototoibashi/espectra.git C:\esp\espectra
```

```sh
git clone https://github.com/kototoibashi/espectra.git ~/esp/espectra
```

## Check your board

Connect the board by USB and find the name of its **serial port**, the name under
which the PC talks to it:

- Windows: Device Manager, "Ports (COM & LPT)", for example `COM3`
- Linux: for example `/dev/ttyUSB0`
- macOS: a name starting with `/dev/cu.`

This page writes `COM3`; replace it with your port. Then run:

```sh
python -m esptool --port COM3 flash-id
```

The output names the chip and the size of the flash memory. You need an original
ESP32 (not an ESP32-S2, S3, C3, C6 and so on) with 2 MB or more.

## Build the firmware

Building means turning source code into the files that go onto the board. You
need two sets of source code: ESP-IDF and ESP-SDR. Each is used at one fixed
**commit** (one exact version in git).

### Set up ESP-IDF

First install what
[Espressif's getting-started guide](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/get-started/)
asks for on your operating system.

ESPectra's reference build used ESP-IDF commit `25fe69f` (version 6.2.0, on the
development branch, not a release). It is also the commit that ESP-SDR itself
specifies for the ESP32. Other versions have not been tested.

Windows (PowerShell). `IDF_TOOLS_PATH` sets the folder that receives the
compilers and other tools; you pass the same folder to the build script later.

```powershell
git clone https://github.com/espressif/esp-idf.git C:\esp\esp-idf
cd C:\esp\esp-idf
git checkout 25fe69f946311abdaf9ad56591f25fedbc20ac98
git submodule update --init --recursive
$env:IDF_TOOLS_PATH = "C:\esp\esp-idf-tools"
.\install.ps1 esp32
```

Linux or macOS:

```sh
git clone https://github.com/espressif/esp-idf.git ~/esp/esp-idf
cd ~/esp/esp-idf
git checkout 25fe69f946311abdaf9ad56591f25fedbc20ac98
git submodule update --init --recursive
./install.sh esp32
```

### Get ESP-SDR and apply the patch

A **patch** is a file that lists changes to source code.
[`look/look.patch`](look/look.patch) adds the `LOOK` command to ESP-SDR.

Windows (PowerShell):

```powershell
git clone https://github.com/ESPARGOS/esp-sdr.git C:\esp\esp-sdr
cd C:\esp\esp-sdr
git checkout 3ab3b65bb62f2d9427ee33c2c3b627427e729294
git submodule update --init --recursive
git apply C:\esp\espectra\firmware\look\look.patch
```

Linux or macOS:

```sh
git clone https://github.com/ESPARGOS/esp-sdr.git ~/esp/esp-sdr
cd ~/esp/esp-sdr
git checkout 3ab3b65bb62f2d9427ee33c2c3b627427e729294
git submodule update --init --recursive
git apply ~/esp/espectra/firmware/look/look.patch
```

Do not skip `git submodule update`: it fetches a signal-processing library
(esp-dsp) that the build requires. Afterwards, `git status --short` should list
`main/common/spectrum.c` and `main/targets/esp32/receiver.c` as modified.

### Build on Windows

[`tools/build_look_firmware.ps1`](../tools/build_look_firmware.ps1) builds the
firmware. Pass all three folders as **absolute paths** (full paths starting with
a drive letter):

```powershell
cd C:\esp\espectra
.\tools\build_look_firmware.ps1 -Sdr C:\esp\esp-sdr -Idf C:\esp\esp-idf -Tools C:\esp\esp-idf-tools
```

| Option | Folder |
|---|---|
| `-Sdr` | ESP-SDR, with the patch applied |
| `-Idf` | ESP-IDF |
| `-Tools` | Where ESP-IDF installed its tools (`IDF_TOOLS_PATH` above) |

On success the script copies `esp_sdr.bin` (the program), `bootloader.bin` (the
small program that starts it) and `partition-table.bin` (the map of the flash
memory) into `firmware\look\`. Git ignores these files.

The script changes the settings of the PowerShell window it runs in. **Open a new
window** for the following steps, then run `cd C:\esp\espectra`.

### Build on Linux or macOS

There is no script for these systems. The commands below were **derived from the
Windows script and have not been run**.

```sh
cd ~/esp/esp-sdr
. ~/esp/esp-idf/export.sh
export IDF_COMPONENT_MANAGER=0
idf.py -B build-look -DIDF_TARGET=esp32 "-DSDKCONFIG=$PWD/build-look/sdkconfig" "-DSDKCONFIG_DEFAULTS=$PWD/sdkconfig.defaults.esp32;$HOME/esp/espectra/firmware/look/sdkconfig.look" build
```

`idf.py` is the build command of ESP-IDF. When the build has succeeded, copy the
three files to where the flashing step expects them:

```sh
cp build-look/esp_sdr.bin build-look/bootloader/bootloader.bin build-look/partition_table/partition-table.bin ~/esp/espectra/firmware/look/
```

Then open a new terminal and run `cd ~/esp/espectra`.

The build setting that ESPectra adds,
[`look/sdkconfig.look`](look/sdkconfig.look), makes the serial link start at
460800 baud (baud is its speed, in bits per second). See
[Serial speed and the CP2102](#serial-speed-and-the-cp2102) for the reason.

## Back up the board

Skip this only if you are sure you will never want what is on the board now. Run
from the ESPectra folder:

```sh
mkdir backup
python -m esptool --chip esp32 --port COM3 read-flash 0 ALL backup/flash-backup.bin
```

This copies the whole flash memory into a file, which can take several minutes.
Do not run the same command again after flashing: it would overwrite your backup.

**Warning: the file may contain passwords and other credentials** that the
previous program stored on the board, such as a Wi-Fi password. Do not share or
publish it. Git ignores the `backup/` folder.

## Flash the firmware

Close any program that is using the serial port, then run this from the ESPectra
folder (one line):

```sh
python -m esptool --chip esp32 --port COM3 write-flash 0x1000 firmware/look/bootloader.bin 0x8000 firmware/look/partition-table.bin 0x10000 firmware/look/esp_sdr.bin
```

The numbers are the positions in flash memory where each file is written. While
this firmware is on the board, the board cannot be used for Wi-Fi or Bluetooth.

## Check that it works

Install what the PC program needs, then ask the board what it is (from the
ESPectra folder):

```sh
python -m pip install -r requirements.txt
python -c "from ismviz.espsdr import EspSdr; s = EspSdr.connect('COM3'); print(s.chip, 'LOOK' in s.caps, s.port.baudrate); s.close()"
```

The expected output is `ESP32SDR True 460800`: the board answers, it has the
`LOOK` command, and the link runs at 460800 baud.

Then start ESPectra and open <http://127.0.0.1:8765/>:

```sh
python -m ismviz --port COM3
```

The page shows `ESP32SDR` near the top and the graphs start moving. Recording
starts at the same time, into files in the current folder; see
[Usage](../docs/usage.md). If the board cannot be used, the reason appears **on
the web page** after a ⚠ mark, not in the terminal.

## Restore the previous firmware

To put back what you saved, run from the ESPectra folder:

```sh
python -m esptool --chip esp32 --port COM3 write-flash 0 backup/flash-backup.bin
```

To install ESP-SDR without ESPectra's change instead, see
[Using unmodified ESP-SDR firmware](#using-unmodified-esp-sdr-firmware).

## Troubleshooting

| Symptom | What to do |
|---|---|
| esptool cannot connect to the board | Some boards do not switch to download (writing) mode by themselves. Hold the **BOOT** button while starting the command and release it once the transfer begins. Also close other programs that use the port, and check that the cable carries data |
| esptool does not know `read-flash` or `write-flash` | esptool is older than 5. Run `python -m pip install "esptool>=5"` |
| PowerShell says running scripts is disabled | This is PowerShell's [execution policy](https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_execution_policies). To allow scripts in this window only, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and build again (closing the window undoes it; a PC managed by an organization may not allow it) |
| `git apply` fails | Check that ESP-SDR is at commit `3ab3b65` and that the patch is not already applied |
| The build cannot find `esp-dsp` | Run `git submodule update --init --recursive` in the ESP-SDR folder |
| The build cannot find `sdkconfig.defaults.esp32` | A relative path was given to the build script. Use absolute paths |
| A change to `sdkconfig.look` has no effect | Delete the `build-look` folder inside ESP-SDR and build again. An existing configuration is not regenerated |
| The page says `no ESP-SDR firmware answering` | Check the port name and that flashing succeeded. On a CP2102 board, also check the serial speed (below) |

### Serial speed and the CP2102

The **CP2102** is a chip on many boards that connects USB to the ESP32's serial
port. Unmodified ESP-SDR starts that link at 2,000,000 baud. The original CP2102
cannot keep up with that speed (its limit is about 1,000,000), so the board
appears dead. This is why ESPectra's build starts at 460800.

Measured on the test board (ESP32-D0WDQ6 with CP2102): at 460800 baud, 40 of 40
captures of 4096 samples succeeded; switching to 1000000 while running lost
communication (a reset of the board recovers it).

**Leave the `--baud` option of `ismviz` unset.** Without it, the program tries
2000000, 460800, 1000000 and 921600 in turn and finds the board.

## Known issues

- The default values of the build script's `-Sdr`, `-Idf` and `-Tools`, and
  relative paths, do not produce a working build. Always pass all three as
  absolute paths. (This follows from reading ESP-IDF's build files; the failure
  was not reproduced.) The script also replaces any `IDF_TOOLS_PATH` you have set
  with the value of `-Tools`.
- `ismviz --baud` accepts only `1000000` or `2000000`, so it cannot select
  460800. Automatic detection, used when the option is absent, does find 460800.

## Using unmodified ESP-SDR firmware

The PC program also works with ESP-SDR as published, without the `LOOK` command.
You do not need ESP-IDF for this, but the board is observed far less often: about
20 times a second instead of about 320.

On a CP2102 board the published program must be changed to start at a lower
speed. [`tools/patch_baud.py`](../tools/patch_baud.py) does that.

1. In the ESPectra folder, make a folder `firmware/upstream` and download these
   three files into it
   ("upstream" means the original ESP-SDR project). They are the files published
   for its [web flasher](https://espargos.net/espsdr/app/flash.html):
   - <https://espargos.net/espsdr/app/firmware/esp32/0-bootloader.bin>
   - <https://espargos.net/espsdr/app/firmware/esp32/1-partition-table.bin>
   - <https://espargos.net/espsdr/app/firmware/esp32/2-esp_sdr.bin>
2. Compare their SHA-256 hashes (fingerprints of the file contents) with the
   `esp32` entry in [`manifest.json`](manifest.json). Use `Get-FileHash <file>`
   in PowerShell, `sha256sum <file>` on Linux, or `shasum -a 256 <file>` on
   macOS.
3. Change the starting speed:

   ```sh
   python tools/patch_baud.py firmware/upstream/2-esp_sdr.bin firmware/upstream/esp_sdr-460800.bin --baud 460800
   ```

4. [Back up the board](#back-up-the-board) if you have not done so, then flash
   all three parts:

   ```sh
   python -m esptool --chip esp32 --port COM3 write-flash 0x1000 firmware/upstream/0-bootloader.bin 0x8000 firmware/upstream/1-partition-table.bin 0x10000 firmware/upstream/esp_sdr-460800.bin
   ```

Points to know about `patch_baud.py`:

- Always give `--baud 460800`. Its default is 921600.
- It accepts exactly one published build, identified by its SHA-256 hash. If
  ESP-SDR publishes new files, the script refuses them.
- Besides the starting speed, it changes a value of 2,000,000 that other parts of
  the program also use. The effect of that on other behaviour has not been
  checked. Building from source, as above, avoids this.

## Why no binaries are distributed

This repository contains only the changes to ESP-SDR: `look/look.patch` and
`look/sdkconfig.look`.

- ESP-SDR is licensed under GPL-3.0-or-later. Distributing built files would also
  require providing exactly the source code they were built from. A fixed commit
  plus a patch is that source, in a form that is easy to inspect.
- A built file kept in a repository can fall out of date without anyone noticing.
  A patch against a named commit either applies or visibly fails.
- It lets you see what you are putting onto a radio device.

## About manifest.json

[`manifest.json`](manifest.json) is a copy of the list that ESP-SDR publishes for
its web flasher, at
<https://espargos.net/espsdr/app/firmware/manifest.json>. It matched the
published file when compared on 2026-12-27. For each chip variant of the build at
commit `3ab3b65` it records file names, flash positions, sizes, SHA-256 and MD5
hashes and flash settings. It contains no firmware files.

Use it to check files you downloaded from ESP-SDR. `tools/patch_baud.py` relies
on one of these hashes. The files you build yourself do not match it.

## License

The firmware is a modified version of
[ESP-SDR](https://github.com/ESPARGOS/esp-sdr) (GPL-3.0-or-later), and
`look/look.patch` is likewise GPL-3.0-or-later; see [LICENSE](../LICENSE). The PC
program (`ismviz/`) is a separate program that talks to the firmware over a
serial link.
