---
title: 記録データと HTTP API
lang: ja
---

# 記録データと HTTP API

[English](../recording.md) · [ドキュメント目次](index.md)

ESPectra は、後から振り返ったり、自分のツールで分析したりできるように、測定した結果を実行している
PC のファイルに残す。このページでは、どのファイルが書かれるか、どれだけの期間残るか、どう読み出すか、
そして動作中のプログラムをスクリプトから操作する方法を説明する。画面の使い方と起動オプションは
[使い方](usage.md) を参照。

## このページで使う言葉

| 言葉 | 意味 |
|---|---|
| スナップショット | ごく短い時間の受信 1 回。プログラムはこれを大量にくり返す |
| 帯域 | ひとまとまりとして扱う周波数の範囲。例: 2.4 GHz 帯。それぞれに短い名前がある (`2g4`、`dect`、`lte_b1` など) |
| チャネル | 帯域の中で個別に集計する区切り。Wi-Fi のチャネル、コードレス電話 (DECT) の搬送波、携帯 (LTE) の帯域を一定幅に区切ったブロック |
| チャネル利用率 | そのチャネルに電波があったスナップショットの割合 (0 から 1) |
| セル | 周波数軸の 0.5 MHz 幅の 1 区画 |
| gain (ゲイン) | 受信の増幅度。チップの段階番号であり、dB の値ではない |
| dBFS | 受信器が表せる最大値を基準にした、デシベル単位の相対的な強さ。校正していないので絶対的な電力ではない |
| ウォーターフォール | 強さの移り変わりを表す図。その 1 本の線が**行**で、セルごとの強さを 1 つずつ持つ |
| 自動巡回 | 帯域を順番に切り替えながら記録すること |
| 指揮権 | 帯域や gain などの受信設定を変える権利 |
| Logger | 自動巡回して記録する役を受け持つプログラム内の部分。起動直後は Logger が指揮権を持つ |
| 広帯域スキャン | 自動巡回が約 1 時間に 1 回行う、900–3600 MHz を順に受信していく動作 |
| JST | 日本標準時 (UTC+9) |
| エポック秒 | 1970-01-01 00:00 UTC からの秒数 |

## 何がどこに書かれるか

場所は、**プログラムを起動したフォルダ**が基準になる。

| 既定の場所 | 内容 | 変更するオプション |
|---|---|---|
| `ismviz-history.db` (動作中は `-wal`、`-shm` が付くファイルもできる) | 1 分ごとにまとめたチャネル利用率 (SQLite のデータベース) | `--db` |
| `history/` (データベースと同じ場所) | 同じ数値を 1 日 1 ファイルにしたもの。履歴の画面が読む | `--history-dir` |
| `data/waterfall/` | ウォーターフォールの行: 受信中の帯域の信号の強さ。約 1 秒に 1 行 | `--waterfall-dir`、`--no-waterfall` |
| なし | チャネル利用率を毎秒 1 行ずつ追記する CSV (指定した場合のみ) | `--log FILE` |
| `data/markers.json` | グラフに重ねる目印の定義。誰かが保存したときに書かれる | `--markers` |

このほか、`data/patrol.json` を作っておくと、プログラムは自動巡回の設定をそこから**読み込む**
([巡回の設定ファイル](usage.md#巡回の設定ファイル))。

記録するのは信号の強さと、そこから求めた数値だけである。復号はしないので、通信の中身は保存されない。
メイン画面の周波数ごとの占有率のグラフも保存しない。データベースが持つのはチャネル単位の数値である。

**何も記録しないで使う:**

```sh
python -m ismviz --port COM3 --db= --no-waterfall
```

`--db=` でデータベースと履歴のファイルが無効になる。このとおりに書くこと。Windows PowerShell 5.1 は
空の引数 `""` を渡さない。

**模擬装置** (`--sim`) では、`--db` や `--waterfall-dir` を指定しない限り、データベース、履歴のファイル、
ウォーターフォールを記録しない。模擬データには模擬であることを示す印が付かないので、必ず専用の
ファイルを指定する。

```sh
python -m ismviz --sim --rr-dwell 0 --db data/sim/sim.db --waterfall-dir data/sim/waterfall
```

## 保持期間と必要な容量

| データ | 既定の保持期間 | オプション |
|---|---|---|
| データベースの行 | 400 日。古い行は、記録している間に 1 日 1 回削除する | `--retention-days` (0 で無期限) |
| 履歴のファイル | 400 日 | `--retention-days` |
| ウォーターフォール (細かいまま) | 今日を含む直近 15 日。その後、要約に変換する | `--waterfall-lossless-days` |
| ウォーターフォール (要約) | データの日付から 400 日 | `--retention-days` |

`--waterfall-lossless-days 0` は変換を無効にする。この場合、細かいままのファイルは削除されない。
`--retention-days` が削除するのは要約のファイルだけだからである。`--log` の CSV も削除されない。

**容量の目安 (見積もりであり、上限ではない)。** 削除は古さだけで決まる。必要な容量は、巡回の設定や
電波の混み具合によって変わる。

| データ | 1 日あたり | 400 日分の合計 |
|---|---|---|
| データベース | 約 3 MB | 約 1.2 GB |
| 履歴のファイル | 約 0.3 MB | 約 0.1 GB |
| ウォーターフォール (細かいまま、15 日分) | 約 7 MB | 約 0.1 GB |
| ウォーターフォール (要約) | 約 2 MB | 約 0.8 GB |
| **全体** | | **約 2 GB** |

データベースと履歴のファイルの値は、組み込みの巡回 1 日分を乱数で埋め、プログラム自身の記録処理で
書き出して求めた。細かいままのウォーターフォールの値は作者の実測 (約 0.3 MB/時間) だが、測定条件の
記録はない。要約の値は作者の見込みで、実測していない。

日ごとのファイル (履歴とウォーターフォール) は、PC のタイムゾーンに関係なく **JST** の 0 時で区切る。

## ディスクに書かれる時期と、終了のしかた

書き込みはまとめて行う。

| データ | 書くとき |
|---|---|
| データベース | 10 分ごと |
| 履歴のファイル | 起動時と 10 分ごと |
| ウォーターフォール | 10 分ごと。書き込み待ちの行が約 2 MB たまれば、それより早く |
| `--log` の CSV | 毎秒 |

そのため、ディスク上のファイル、履歴の画面、画面のウォーターフォールのうち記録から埋める部分は、
最大で約 10 分遅れる。

**終了するときは、端末で Ctrl+C を押す。** メモリにたまっている分を、データベースとウォーターフォールの
ファイルに書き込んでから終了する。終了時に履歴のファイルは書き直さず、次の起動時に反映する。

端末のウィンドウを閉じる、プロセスを強制終了する、停電、SIGTERM による停止 (`systemctl stop` や
`docker stop` が通常送る信号) では、最大で約 10 分の記録が失われることがある。サービスとして動かす
場合は SIGINT で止めるようにする (systemd なら `KillSignal=SIGINT`。未確認)。

## 帯域名とチャネル

データベース、ファイル、コマンドラインツール、HTTP API は、次の名前を使う。

| `band` | 内容 | MHz | `channel` の値 | ウォーターフォール 1 行のセル数 |
|---|---|---|---|---|
| `2g4` | Wi-Fi / Bluetooth の 2.4 GHz 帯 | 2400–2483.5 | 1–13 (Wi-Fi のチャネル) | 167 |
| `5g` | Wi-Fi の 5 GHz 帯 (初代 ESP32 では使えない) | 5170–5835 | 36–165 (Wi-Fi のチャネル) | 1330 |
| `dect` | コードレス電話 | 1893.65–1906.35 | 0–6 (搬送波の番号。中心は 1895.616 + 1.728 × 番号 MHz) | 25 |
| `lte_b40` | LTE バンド 40 | 2300–2400 | 2305–2395 | 200 |
| `lte_b41` | LTE バンド 41 | 2496–2690 | 2501–2681 | 388 |
| `lte_b1` | LTE バンド 1 の下り (基地局→端末) | 2110–2170 | 2115–2165 | 120 |
| `lte_b1_ul` | LTE バンド 1 の上り (端末→基地局) | 1920–1980 | 1925–1975 | 120 |
| `lte_b3` | LTE バンド 3 の下り | 1805–1880 | 1810–1870 | 150 |
| `lte_b3_ul` | LTE バンド 3 の上り | 1710–1785 | 1715–1775 | 150 |
| `lte_b8` | LTE バンド 8 の下り | 925–960 | 930–950 | 70 |
| `lte_b8_ul` | LTE バンド 8 の上り | 880–915 | 885–905 | 70 |
| `lte_b42` | LTE バンド 42 | 3400–3600 | 3410–3590 | 400 |

LTE の帯域の `channel` は、帯域の下端から 10 MHz 幅 (`lte_b42` は 20 MHz 幅) で区切ったブロックの
中心周波数 (MHz) である。事業者が実際に使う搬送波の区切りではない。帯域の上端に残る 1 ブロック未満の
部分は集計しない。

この表にあることは、受信できることを意味しない。[受信できる帯域と測定結果](measurements.md) を参照。

## 1 分ごとの利用率 (SQLite データベース)

テーブルは 1 つで、帯域、分、チャネル、gain の組ごとに 1 行を持つ。

```sql
CREATE TABLE minute_channel (
  band TEXT NOT NULL, ts INTEGER NOT NULL, channel INTEGER NOT NULL,
  gain INTEGER NOT NULL DEFAULT -1,
  n INTEGER NOT NULL, util_sum REAL NOT NULL, util_max REAL NOT NULL,
  PRIMARY KEY (band, ts, channel, gain)
) WITHOUT ROWID
```

| 列 | 意味 |
|---|---|
| `band`、`channel` | 上の表を参照 |
| `ts` | その分の開始時刻 (エポック秒) |
| `gain` | 受信に使った gain。-1 は自動調整 (`--gain auto`) か不明 |
| `n` | その分のサンプル数 |
| `util_sum` | サンプルの合計。**平均利用率 = `util_sum / n`** |
| `util_max` | サンプルの最大値 |

**サンプル**は、約 1 秒間のチャネル利用率である。1 回のスナップショットで、チャネルのうち 1 MHz 以上
(2 セル以上) がしきい値を超えると「使用中」と数える。しきい値は、ノイズフロア (どこからも電波が出て
いないときの強さ) に余裕分 (既定 8 dB) を足した値である。推定の方法は [仕組み](algorithm.md) を参照。

組み込みの設定では、巡回で帯域を訪れている間、gain を 1 秒ごとに切り替える (**gain 切替記録**)。
この場合は、1 つの gain で受信した 1 秒の区間が 1 サンプルになり、その gain の行に記録する。

データベースに入らないのは、帯域を切り替えた直後の 3 秒、gain を変えた直後の 0.5 秒、
広帯域スキャン、ボードが接続されていない間である。誰かが指揮権を持っている間は、その人が選んだ帯域を
記録する。

例: Wi-Fi チャネル 11 の新しい記録を表示する。次の内容をデータベースのあるフォルダに `query.py`
として保存し、`python query.py` を実行する。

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

データベースはプログラムの動作中でも読める。バックアップとしてコピーする場合は、先にプログラムを
終了する。

## 履歴のファイル

履歴の画面はデータベースに問い合わせない。プログラムが書き出した普通のファイルをブラウザが取得し、
ブラウザ側で集計する。

- `history/YYYY-MM-DD.json.gz`: 1 日 (JST) につき 1 つの、gzip で圧縮した JSON ファイル。今日と昨日の
  分は 10 分ごとに書き直し、欠けている日は起動時に作る。
- `history/index.json`:
  `{"v": 1, "generated_at": ..., "first": ..., "last": ..., "days": ["YYYY-MM-DD", ...]}`。
  `first` と `last` は、記録がある最初と最後の分 (エポック秒) である。記録がなければ `null`。

1 日分のファイルは `{"v": 1, "day": "YYYY-MM-DD", "series": [...]}` で、系列は次の形である。

```text
[band, gain, channel, t0, [dt, ...], [n, ...], [mean_e4, ...], [max_e4, ...]]
```

4 つの配列は、記録がある 1 分につき 1 要素を持つ。`t0` は最初の分 (エポック秒)、`dt` は 1 つ前の要素
からの秒数 (先頭は 0)、`n` はサンプル数、`mean_e4` と `max_e4` は利用率の平均と最大を 10000 倍した値
である。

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

履歴の画面が表示するのは、組み込みの巡回に含まれる 10 帯域だけである (`lte_b40` と `5g` は出ない)。

## CSV の取り出し方

| 方法 | ファイル | 列 |
|---|---|---|
| 履歴の画面の「記録CSV」ボタン | `ism_history.csv` | `epoch,time_local,util_ch<n>,...`: 選んでいる帯域と gain の平均利用率 (0–1)。グラフの点 1 つにつき 1 行 (表示期間に応じて 1 分、5 分、30 分、2 時間ごと)。`time_local` の中身は実際には UTC である |
| `--log FILE` | 指定したファイル | `time,ch<n>,...`: `--band` で指定した帯域 (既定 `2g4`) の利用率 (0–1) を毎秒 1 行。**その帯域を受信している間だけ**書く。時刻はタイムゾーンの付かない PC の現地時間。データベースが除く切り替え直後の秒も含む |
| `waterfall_log dump` (後述) | 標準出力 | セルごとの信号の強さ |
| メイン画面の「CSV」ボタン | `ism_occupancy.csv` | `freq_mhz,occupancy,avg_db,max_db,floor_db`: 記録ではなく、いま画面に表示している値 |

`<n>` は、帯域の表にある `channel` の値である。

## ウォーターフォールのファイル (.wfl)

信号の強さそのものを残すので、過去のウォーターフォールを描き直したり、後から別のしきい値で調べ直したり
できる。Web 画面も、開いたときに直近の分を埋めるためにこのファイルを使う。

### 1 行の内容

約 1 秒ごとに (`lte_b42` のように帯域が非常に広く、ひと通り受信するのに時間がかかる場合は、より長い
間隔で)、受信中の帯域の各セルの直近の強さを、生の dBFS 値 (画面でかける gain 補正をしない値) で、
時刻、帯域、gain とともに保存する。

- 行は **1 秒間の最大値ではない**。直近の 1 sweep (帯域のすべての受信周波数をひと通り回ること) の最大値
  なので、その 1 秒の前半にあった短い送信は含まれないことがある。
- 集計窓 (既定 30 秒) の間に一度も受信していないセルは「未観測」(NaN) になる。それ以外のセルは、以前の
  sweep の値がくり返されることがある。受信周波数を何段階かに分ける広い帯域で起きる。
- データベースが除く、帯域や gain を切り替えた直後の値も含まれる。
- 誰かが指揮権を持っている間も書く。

広帯域スキャンは、帯域名 `survey` で保存する。行はスキャンの全範囲 (既定は 900–3600 MHz、5400 セル) を
持ち、そのうち受信中の 17 MHz だけに値が入る。1 回のスキャンは約 5.3 分なので、この行は 1 時間に最大で
約 318 行になる。この行を表示する画面はなく、下で説明するツールで読み出す。

### 細かい記録と要約

ファイル名は `YYYY-MM-DD.lossless.wfl` か `YYYY-MM-DD.lossy.wfl` である (日付は JST)。

| ファイル | 行 | 強さの刻みと範囲 |
|---|---|---|
| lossless (細かいまま) | `now`: 約 1 秒に 1 行 | 0.25 dB 刻み、-100.00 から +27.75 dBFS |
| lossy (要約) | `avg10`: 10 秒間の平均電力。`maxmin`: 1 分間のセルごとの最大値 (名前に反して最大値だけである)。どちらも帯域と gain ごと。時刻は区間の開始時刻 | 1 dB 刻み、-100 から +27 dBFS |

範囲を超える値は端の値になる。したがって -100 は「-100 以下」のことがある。

「lossless」は、0.25 dB に丸めた後は情報が失われないという意味である。直近 15 日より古いファイルは、
起動時と、記録中に日付 (JST) が変わったときに変換する。新しいファイルを書き終えてから、元のファイルを
削除する。変換している間は受信が止まる。

ファイルに周波数軸は保存しない。`i` 番目 (0 から数える) のセルの中心は次の式で求める。

```text
帯域の下端 + 0.25 + 0.5 × i   (MHz)
```

`survey` の行の下端は、巡回の設定の `scan` の項目の下限 (既定 900) である。この値はファイルに残らない
ので、スキャンの範囲を変えた場合は控えておく。

### バイナリ形式

ファイルは、ブロックを順に追記したものである。ヘッダーの整数はビッグエンディアンである。

| 位置 | 長さ | 内容 |
|---|---|---|
| 0 | 4 | 文字列 `WFB1` |
| 4 | 1 | 0 = lossless、1 = lossy |
| 5 | 4 | ペイロードの長さ |
| 9 | 4 | 保存されている (圧縮後の) ペイロードの CRC32 |
| 13 | 上記の長さ | zlib で圧縮したペイロード |

展開したペイロードは、レコード数 (uvarint) と、それに続くレコードの列である。1 レコードは次のとおり。

| 項目 | 型 | 内容 |
|---|---|---|
| time | svarint | 1970-01-01 UTC からのミリ秒。ブロックの最初のレコードは値そのもの、以降は 1 つ前のレコードとの差 |
| band | uvarint | 0 `2g4`、1 `5g`、2 `dect`、3 `lte_b40`、4 `lte_b41`、5 `lte_b1`、6 `lte_b1_ul`、7 `lte_b3`、8 `lte_b3_ul`、9 `lte_b8`、10 `lte_b8_ul`、11 `lte_b42`、12 `survey` |
| gain | svarint | gain。-1 は自動調整か不明 |
| kind | uvarint | 0 `now`、1 `avg10`、2 `maxmin` |
| cells | uvarint | セル数 `n` |
| flags | 1 バイト | 値 1 のビット: 有効ビット列が続く。値 2 のビット: 値は差分である |
| bitmap | (n+7)/8 バイト (端数は切り捨て) | flags の 1 が立つときだけ。下位ビットから順で、1 = 観測した |
| values | svarint × n | 強さ = 値 × 刻み (0.25 または 1 dB)。flags の 2 が立つときは、**同じブロック内**で帯域、gain、kind、セル数が同じ直近のレコードの値に足す |

uvarint は LEB128 形式である。1 バイトに 7 ビットずつ下位から入れ、最後のバイト以外は最上位ビットを
立てる。svarint は、符号付きの数を 0、-1、1、-2、... → 0、1、2、3、... と対応させてから uvarint に
したものである。未観測のセルの値は測定値としては無視するが、後のレコードが差分の基準にすることがあるので
保持しておく。

帯域の番号は、末尾に追加するだけで変更しない。

## ウォーターフォールの読み出し: `waterfall_log`

リポジトリのフォルダで実行する。

```sh
python -m ismviz.waterfall_log info
python -m ismviz.waterfall_log dump --band 2g4 --from 2026-12-27T08:00:00+09:00 --to 2026-12-27T09:00:00+09:00 --step 10 > 2g4.csv
python -m ismviz.waterfall_log dump --band survey --format json > scan.jsonl
python -m ismviz.waterfall_log --dir data/sim/waterfall info
```

`info` はファイルの一覧と行数を表示する。出力例:

```text
2026-12-27.lossless.wfl: 9741 bytes
rows lossless 2g4 now: 68
rows lossless dect now: 45
rows lossless survey now: 6
```

| オプション | 意味 |
|---|---|
| `--dir D` | 読むフォルダ (既定 `data/waterfall`)。`info` や `dump` **より前**に書く |
| `--from T`、`--to T` | 時刻の範囲。`--to` の時刻そのものは含まない。エポック秒か、`2026-12-27T08:00:00+09:00` の形式。`+09:00` などの時差を省くと PC の現地時間とみなす |
| `--band 名前` | 1 つの帯域だけを出力する |
| `--step S` | `S` 秒につき最大 1 行に間引く |
| `--format` | `csv` (既定) か `json` (1 行に 1 つの JSON オブジェクト) |

- CSV の列は `epoch,time_jst,band,gain,kind,mode,cells_db` である。`cells_db` は全セルの値を空白 1 つで
  区切って並べたもので、未観測のセルは空の項目になる。`split()` ではなく `split(" ")` で分割する。
- JSON のキーは `ts`、`time_jst`、`band`、`gain`、`kind`、`mode`、`values_db` (未観測は `null`) である。
- `--step` は、帯域、gain、kind を区別せず、対象の行全体をまとめて間引く。`--band` と組み合わせて使う。
  その場合でも、残るのは先に現れた gain の行であり、要約のファイルでは `maxmin` の行が落ちることがある。
- Windows PowerShell 5.1 の `>` はファイルを UTF-16 で保存する。読むときは UTF-16 を指定する
  (Python なら `open("2g4.csv", encoding="utf-16")`)。
- 読めるのはディスクに書かれた分だけなので、直近の約 10 分はまだないことがある。データがないときは、
  `info` は何も表示せず、CSV の `dump` は見出し行だけを出力する。

## 記録を比較する前に

記録には、**測定時の設定が保存されない**。次の条件が同じ期間どうしで比較し、変えた場合は日付を控える。

- しきい値の余裕分 (`--margin`、または「しきい値」のつまみ)
- 集計窓 (`--window`、または「集計窓」)。ノイズフロアはこの時間の値から推定する
- 受信の方法 (`--mode`。改造していないファームウェアはスナップショットがずっと少ない)
- `--dwell`。続けて取り込んだものを 1 回のスナップショットにまとめる**回数**であり、秒数ではない
  (巡回の設定ファイルの `dwell` と `--rr-dwell` は、帯域にとどまる秒数である)
- サンプルレート (`--rate`) と、集計から除く周波数 (`--mask`)
- ボード、アンテナ、設置場所、巡回の設定

画面で変えたしきい値と集計窓は、**指揮権が Logger に戻った後も**、プログラムを再起動するまで残る。

gain が違う利用率どうしは比較できないため、行は gain ごとに分けて記録している。

## HTTP サーバー

### 接続できる範囲と安全性

**認証も暗号化もない。** 初期状態では、サーバーはその PC 自身 (`127.0.0.1`) からの接続だけを受け付ける。
`--bind 0.0.0.0` を付けると、このポートに接続できる人は誰でも、リアルタイムの表示の閲覧、記録の
ダウンロード、設定の変更、マーカー定義の上書きができる。

サーバーは、`Host` ヘッダーが `localhost`、`.local` か `.ts.net` で終わる名前、ループバックまたは
プライベート IP アドレスのいずれでもない要求を拒否する (ポート番号を指定した場合は `--http` と一致する必要がある)。この確認は、
閲覧した Web ページがブラウザに自分のネットワーク内のサーバーを操作させる攻撃 (DNS リバインディング)
を防ぐだけのもので、**アクセス制御ではない**。指揮権は、協力して使う人どうしの調整のためのもので、
安全対策ではない。認証を追加せずに、ポート転送、公開トンネル、Tailscale Funnel、リバースプロキシで
外へ出してはならない。[ネットワークに公開するとき](usage.md#ネットワークに公開するとき) も参照。

### エンドポイント

| 要求 | 内容 |
|---|---|
| `GET /`、`/wall.html`、`/history.html`、`/client-config.js` | Web 画面とそのスクリプト |
| `GET /events` | リアルタイムのデータを流し続ける |
| `POST /config` | 指揮権の取得と返還、受信設定の変更 |
| `GET /api/markers`、`POST /api/markers` | マーカー定義の読み出しと置き換え |
| `GET /data/history/index.json`、`GET /data/history/YYYY-MM-DD.json.gz` | 履歴のファイル |
| `GET /data/waterfall/YYYY-MM-DD.lossless.wfl` (または `.lossy.wfl`) | ウォーターフォールのファイル |

`data/` の下のほかのファイルはダウンロードできない。`/data/...` のアドレスは、ファイルをディスクの
どこに置いても変わらない。その種類の記録が無効な場合やファイルがない場合は 404 になる。`ETag` と、
単一の範囲指定 (Range) に対応する。過去のデータを検索する API はないので、ファイルを取得して使う。
Windows PowerShell では、`curl` の代わりに `curl.exe` と入力する。

```sh
curl -s http://127.0.0.1:8765/data/history/index.json
curl -s --compressed -o day.json http://127.0.0.1:8765/data/history/2026-12-27.json.gz
curl -s -O http://127.0.0.1:8765/data/waterfall/2026-12-27.lossless.wfl
```

## スクリプトから使う HTTP API

### 指揮権の取得と返還

起動直後は Logger が指揮権を持つ。1 つの帯域にとどまりたいスクリプト (や人) は、指揮権を取って作業し、
終わったら返す。指揮権には期限があり、最後に受け付けた要求から 600 秒で切れて、自動巡回が再開する。

`_client` は自分で決める識別子、`_name` は他の利用者に表示する名前、`_force` は現在の持ち主から指揮権を
取る指定である。POSIX シェル (Linux、macOS、Git Bash) の例:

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

最後の応答は Logger の名前「Logger (巡回記録)」で、日本語の文字はエスケープされている。Windows
PowerShell では `curl` が通常は別のコマンドを指すため、次のように書く。

```powershell
$url = "http://127.0.0.1:8765/config"
Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" `
  -Body '{"_client":"my-script","_name":"my script","_force":true,"band":"dect"}'
Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" `
  -Body '{"_client":"my-script","_release":true}'
```

- 返還以外のすべての要求に `_name` を付ける。省くと名前が `viewer` になる。
- 応答は要求を受け付けたことを示すだけで、変更は少し後に反映される。結果やボードのエラーは
  `/events` で確認する。
- 返還すると、Logger はその帯域の訪問時間だけ今の帯域にとどまり、その後、巡回を続ける。今の帯域が巡回に
  含まれない場合 (`lte_b40` など) は、最後に巡回していた帯域に戻る。
- 指揮権を持っている間は、ほかの帯域は記録されず、広帯域スキャンも行わない。選んだ帯域は通常どおり
  記録される。
- 指揮権を取るときは `band` も指定する。指定しないと受信はその時点の状態のままになり、広帯域スキャン中
  であればスキャンの 1 区画にとどまる ([既知の不具合](#既知の不具合) を参照)。

### `POST /config`

本文は 4096 バイト以下の JSON オブジェクトで、`Content-Type` ヘッダーは `application/json` と完全に
一致させる。

| キー | 値 | はたらき |
|---|---|---|
| `_client` | 文字列 | 自分の識別子 |
| `_name` | 文字列 (先頭の 40 文字を使う) | 他の利用者に表示する名前 |
| `_force` | `true` | 指揮権を取る |
| `_release` | `true` | 指揮権を返す (持っていなければ何もしない) |
| `band` | 帯域名 | 帯域を切り替える。gain はその帯域の既定値になる |
| `gain` | 数値か `"auto"` | gain を指定する (ボードの範囲に制限される) |
| `margin_db` | 数値 | しきい値の余裕分。1–40 dB に制限される |
| `window_s` | 数値 | 集計窓。2–600 秒に制限される |
| `reset` | `true` | 画面用の統計を消す (記録は残る) |
| `activity` | `true` | 何も変えず、指揮権の期限だけを延ばす |

| 状態コード | 意味 |
|---|---|
| 200 | 受け付けた。`{"controller": 名前}` |
| 400 | `Content-Type` の誤り、JSON の誤り、未知のキー、不正な値 |
| 403 | `Host` ヘッダーが許可されていない |
| 409 | 指揮権を持っていない: `{"error": ..., "controller": ..., "command": "logger" か "operator"}`。持ち主が Logger でも、エラー文は「another operator holds control」になる |

自動巡回が無効な場合 (`--rr-dwell 0`) は指揮権が不要で、`_client` のない要求も受け付け、`controller` は
`null` になる。

### `GET /events`

Server-Sent Events 形式の配信である。接続は開いたままになり、サーバーは `data: {JSON}` の形の行を送る。
受信中は帯域をひと通り受信するごとに 1 行届き (毎秒最大約 7 行)、新しいデータがないときは `: ping` の
行が届く。ボードへの接続中とエラーの後は、
`status` だけを送る。

| 項目 | 内容 |
|---|---|
| `status` | `state` (`connecting`、`running`、`error`)、`message` (エラー文)、`chip`、`simulated`、`looks` (統計に含まれるスナップショット数) など |
| `config` | `band`、`command` (`logger`、`operator`、自動巡回が無効なら `free`)、`controller` (`id`、`name`)、`next_band`、`switch_in`、`hold_in` (指揮権の残り秒数)、`gain`、`margin_db`、`window_s`、`patrol_sequence`、`survey` など |
| `freqs` | セルの中心周波数 (MHz) |
| `occupancy`、`now_db`、`avg_db`、`max_db`、`floor_db`、`threshold_db` | セルごとの値 (値がなければ `null`) |
| `channels` | `[{"n": チャネル, "mhz": 中心, "util": 利用率, "label": 表示名}, ...]` |

ここでの `occupancy` と `util` は集計窓 (既定 30 秒) 全体の値であり、データベースの 1 秒ごとのサンプル
とは異なる。強さは画面表示用に帯域の既定 gain の水準へ補正されている。巡回で gain を 1 秒ごとに
切り替えている間は、強さ、`occupancy`、`util` はすべての gain の結果を合成した値になる
([gain 合成表示](algorithm.md#gain-合成表示))。アドレスに `?composite=0` を付けると現在の gain だけの値
(強さの補正はかかる)、`?normalize=0` を付けると現在の gain の生の dBFS 値になる。`config` の `dwell` は `--dwell` の回数で、
`patrol_sequence` の中の `dwell` は秒数である。

状態を 1 回だけ読む例 (`python readstate.py`):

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

見るだけのスクリプトは、アドレスに `?client=` を付けないこと。指揮権の持ち主の識別子で開いた配信が
閉じると、指揮権が解放される。

### `GET` と `POST /api/markers`

マーカーはグラフに重ねる目印で、形式は [周波数マーカー](usage.md#周波数マーカー) にある。`POST` は
**すべての定義を置き換える**。指揮権は不要なので、先に控えを取っておく。

```sh
curl -s -o markers-backup.json http://127.0.0.1:8765/api/markers
curl -s -X POST http://127.0.0.1:8765/api/markers -H "Content-Type: application/json" \
  --data-binary @markers-backup.json
# {"ok": true}
```

Windows PowerShell の場合:

```powershell
$url = "http://127.0.0.1:8765/api/markers"
Invoke-WebRequest -UseBasicParsing $url -OutFile markers-backup.json
Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json" -InFile markers-backup.json
```

本文は 64 KiB まで、グループは 1–32 個である。定義に誤りがあると状態コード 400 が返る。

## 既知の不具合

| 不具合 | 実際の動きと対処 |
|---|---|
| ウォーターフォールの行に短い送信が残らないことがある | 行は直近の 1 sweep の値であり、1 秒間の最大値ではない |
| 異常終了で途切れたブロックがあると、その後ろが読めない | 書き込み中にプログラムが落ちると、同じ日のファイルにその後追記した行は `waterfall_log` から見えず、要約に変換するときに失われる (Web 画面は読める)。必要な場合は、15 日たつ前にその `.lossless.wfl` ファイルを別の場所へコピーする |
| 広帯域スキャン中に帯域を指定せず指揮権を取ると (「指揮権を取る」を含む)、一部分だけの行が記録される | 帯域を選ぶまで、受信は 17 MHz の 1 区画にとどまる。その間のウォーターフォールの行は `survey` として保存されるが、スキャンの全範囲ではなくその区画だけ (34 セル) を持ち、位置は記録されないので、上の周波数の式は使えない。ほかの行とセル数が違う `survey` の行は読み飛ばす |
| 長く止めた後、履歴の画面に数分の欠けが出ることがある | 2 日以上止めると、停止直前の数分がデータベースにあっても履歴の画面に出ないことがある。`history/` のその日のファイルを消して起動し直す |
| 「記録CSV」の時刻の列 | 列名は `time_local` だが、中身は UTC である |
| Windows の `waterfall_log` の CSV に空行が入る | 行末が CR CR LF になる。`--format json` を使うか、空行を読み飛ばす |
| SIGTERM で止めると保存されない | 最大で約 10 分の記録が失われる。Ctrl+C (SIGINT) で止める |
| しきい値と集計窓の変更が、指揮権を返した後も残る | 再起動するまで記録の値に影響する |
| `--mask` の値の指定が無視される | 何も除かれなくなり、既定の 2440 MHz も除かれない。こうして取った記録は既定の記録と条件が異なる |
| 指揮権が強制されない | `_force` を付けて `_client` を省いた要求は、他の人が指揮権を持っていても設定を変える。持ち主の識別子は `/events` で全閲覧者に見えるため、誰でも持ち主として操作できる |
| 指揮権が意図せず解放される | 持ち主の識別子で開いた配信がどれか 1 つ閉じると解放される。メイン画面の再読み込みなどで起きる |

Web 画面に関する不具合は、使い方の [既知の不具合](usage.md#既知の不具合) を参照。
