---
title: ESPectra documentation
---

# ESPectra documentation

[日本語](jp/index.md) · [GitHub repository](https://github.com/kototoibashi/espectra)

ESP32ボード1枚でWi-Fi・DECT・LTEなどの電波の混み具合を長期記録し、ブラウザで見るツールである。
どの周波数が、いつ、どれくらい使われているかを数か月単位で残せる。

ESPectra turns one ESP32 board and a PC into a logger of how busy the radio
spectrum around you is, viewed in a web browser. Besides the 2.4 GHz band used
by Wi-Fi and Bluetooth, it can receive cordless phones (DECT) and some mobile
phone (LTE) bands, and it keeps **which frequencies are in use, when, and how
much** for months. It only measures signal strength; it does not decode
anything.

> **ESPectra is built on [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) by
> [ESPARGOS](https://github.com/ESPARGOS).** ESP-SDR is what makes an ESP32
> usable as a radio receiver.

![Main page of the web UI (in Japanese) showing the 2.4 GHz band](images/ui-main.png)

![LTE Band 1 downlink power spectrum with carrier allocations](images/lte-b1-spectrum-markers.svg)

LTE Band 1 downlink (2110-2170 MHz) recorded at the observation site, with Japanese carrier allocations. The notch at 2130-2135 MHz is the satellite-direct (NTN) reserve in docomo's allocation.

## Try it

- [Try it without a board](https://github.com/kototoibashi/espectra/blob/master/README.md#try-it-without-a-board):
  see the web pages with simulated signals.
- [Run with a board](https://github.com/kototoibashi/espectra/blob/master/README.md#run-with-a-board):
  the steps for a board with the original ESP32 (later chips such as the S3 or
  C3 are not supported yet).

## Use it

- [Usage](usage.md): the web pages and their Japanese button labels, the
  automatic patrol (recording one band after another), startup options and
  troubleshooting.

## Find out what it can receive

- [What can be received](measurements.md): which bands work, which do not, and
  the measurements behind each verdict.

## Understand how it works

- [How it works](algorithm.md): how ESPectra estimates the share of time a
  signal is present from many very short receptions.

## Use the recorded data

- [Recorded data and HTTP API](recording.md): the files written on the PC, and
  the web addresses other programs can use to read data.

## Build the firmware

- [Firmware](https://github.com/kototoibashi/espectra/blob/master/firmware/README.md)
  ([Japanese](https://github.com/kototoibashi/espectra/blob/master/firmware/README.ja.md)):
  how to build the program that runs on the board, back up the board and write
  the program to it. No prebuilt firmware is distributed.

## Read the lab log

- [Band survey log](band-survey-2026-12-25.md): dated notes from the
  investigation of which bands the board receives.

## Project overview

- [README](https://github.com/kototoibashi/espectra/blob/master/README.md)
  ([Japanese](https://github.com/kototoibashi/espectra/blob/master/README.ja.md)):
  what you need, cautions before use, and the license.
