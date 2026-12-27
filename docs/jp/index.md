---
title: ESPectra ドキュメント
lang: ja
---

# ESPectra ドキュメント

[English](../index.md) · [GitHub リポジトリ](https://github.com/kototoibashi/espectra)

ESPectra は、ESP32 ボード 1 枚と PC で、身の回りの電波の混み具合を記録してブラウザで見るツールである。
Wi-Fi や Bluetooth が使う 2.4 GHz 帯に加えて、コードレス電話 (DECT) や携帯電話 (LTE) の一部の帯域も受信でき、
**どの周波数が、いつ、どれくらい使われているか**を数か月単位で残せる。
扱うのは電波の強さだけで、通信の中身は読まない (復号しない)。

> **ESPectra は [ESPARGOS](https://github.com/ESPARGOS) の [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) を土台にしている。**
> ESP32 を電波の受信機として使えるのは ESP-SDR のおかげである。

![2.4 GHz 帯を表示したメイン画面](../images/ui-main.png)

![LTE Band 1 下りのパワースペクトラムと事業者割当](../images/lte-b1-spectrum-markers.svg)

観測地で記録した LTE Band 1 下り (2110-2170 MHz) と日本の事業者割当。2130-2135 MHz の窪みは docomo 割当内の衛星ダイレクト (NTN) 予約帯である。

## 試す

- [まず試す (ボード不要)](https://github.com/kototoibashi/espectra/blob/master/README.ja.md#まず試す-ボード不要):
  模擬信号で画面を確認する。
- [実機で使う](https://github.com/kototoibashi/espectra/blob/master/README.ja.md#実機で使う):
  初代 ESP32 を載せたボードで動かす手順 (S3 や C3 などの後継チップは未対応)。

## 使う

- [使い方](usage.md): 画面とボタン、自動巡回 (帯域を順番に切り替えて記録する動作)、起動オプション、
  困ったときの対処。

## 何が受信できるかを知る

- [受信できる帯域と測定結果](measurements.md): 受信できる帯域とできない帯域、それぞれの判定の根拠となる測定。

## 仕組みを理解する

- [仕組み](algorithm.md): ごく短い受信を何度もくり返して、電波が出ていた時間の割合を推定する方法。

## 記録したデータを利用する

- [記録データと HTTP API](recording.md): PC に保存されるファイルと、ほかのプログラムがデータを読み出すための
  Web のアドレス。

## ファームウェアを作る

- [ファームウェアの作り方](https://github.com/kototoibashi/espectra/blob/master/firmware/README.ja.md)
  ([英語版](https://github.com/kototoibashi/espectra/blob/master/firmware/README.md)):
  ボードで動くプログラムをビルドし、ボードをバックアップして書き込むまでの手順。
  ビルド済みのファームウェアは配布していない。

## 調査の記録を読む

- [帯域調査の記録](band-survey-2026-12-25.md): どの帯域を受信できるかを調べたときの、日付順の記録。

## プロジェクトの概要

- [README](https://github.com/kototoibashi/espectra/blob/master/README.ja.md)
  ([英語版](https://github.com/kototoibashi/espectra/blob/master/README.md)):
  必要なもの、使う前の注意、ライセンス。
