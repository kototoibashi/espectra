# ファームウェアの作り方

[English](README.md) · [プロジェクトの README](../README.ja.md)

**ファームウェア**は、ESP32 本体で動くプログラムである。ESPectra では、ボードが電波を受信し、
結果を USB 経由で PC に渡すために必要になる。中身はオープンソースのファームウェア
[ESP-SDR](https://github.com/ESPARGOS/esp-sdr) に `LOOK` という命令を足したものである。
`LOOK` は**スナップショット** (1 回の短い受信) を平均せずに 1 回ずつ PC へ送る。
これにより PC 側で、周波数ごとに電波が出ていた回数を数えられる。

ビルド済みのファームウェアは配布していないので、自分でビルドして**書き込む** (ボードのフラッシュメモリに入れる)。
このページはその手順を順に説明する。**書き込むと、ボードに入っていたプログラムは消える。**

## 必要なもの

- **初代 ESP32** を載せ、フラッシュメモリが 2 MB 以上ある開発ボードと、データ通信ができる USB ケーブル。
  ESP32-S2 / S3 / C3 / C6 などの後継チップは未対応である (5 GHz を受信できる ESP32-C5 などには、今後対応したい)。
  動作を確認したのは ESP32-D0WDQ6 と CP2102 (USB シリアル変換チップ) を載せたボード 1 種類である。
- git と Python 3.10 以上が使える PC。Linux や macOS で `python` が見つからない場合は `python3` と入力する。
- **esptool** 5 以降。ボードの読み書きに使う Espressif のツールである。

  ```sh
  python -m pip install "esptool>=5"
  ```

- **ESP-IDF**。ESP32 のプログラムをビルドするための Espressif の開発環境である。準備の手順は後述する。
- このリポジトリのコピー。

以下の例では、すべてを 1 つのフォルダーにまとめる。Windows は `C:\esp`、Linux と macOS は `~/esp` である。
別の場所を使う場合は、パスを読み替える。

```powershell
git clone https://github.com/kototoibashi/espectra.git C:\esp\espectra
```

```sh
git clone https://github.com/kototoibashi/espectra.git ~/esp/espectra
```

## ボードを確かめる

ボードを USB でつなぎ、**シリアルポート**の名前 (PC がボードと通信するときの名前) を調べる。

- Windows: デバイスマネージャーの「ポート (COM と LPT)」。例: `COM3`
- Linux: 例: `/dev/ttyUSB0`
- macOS: `/dev/cu.` で始まる名前

このページでは `COM3` と書くので、自分のポート名に置き換える。次を実行する。

```sh
python -m esptool --port COM3 flash-id
```

出力にチップ名とフラッシュメモリの容量が表示される。必要なのは、初代 ESP32
(ESP32-S2 / S3 / C3 / C6 などではないもの) で、容量が 2 MB 以上のボードである。

## ファームウェアをビルドする

ビルドとは、ソースコードからボードに書き込むファイルを作ることである。ソースコードは ESP-IDF と
ESP-SDR の 2 つが必要で、どちらも決まった**コミット** (git で特定できる 1 つの版) を使う。

### ESP-IDF を準備する

先に、[Espressif の導入ガイド](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/get-started/)
が使用する OS 向けに求めているものを入れる。

ESPectra の基準ビルドには、ESP-IDF のコミット `25fe69f` を使った (バージョン 6.2.0。
正式リリースではなく開発用ブランチ上の版)。ESP-SDR 自身が ESP32 向けに指定しているコミットでもある。
ほかの版は試していない。

Windows (PowerShell)。`IDF_TOOLS_PATH` はコンパイラなどのツールを入れるフォルダーの指定で、
同じフォルダーを後でビルドスクリプトにも渡す。

```powershell
git clone https://github.com/espressif/esp-idf.git C:\esp\esp-idf
cd C:\esp\esp-idf
git checkout 25fe69f946311abdaf9ad56591f25fedbc20ac98
git submodule update --init --recursive
$env:IDF_TOOLS_PATH = "C:\esp\esp-idf-tools"
.\install.ps1 esp32
```

Linux または macOS:

```sh
git clone https://github.com/espressif/esp-idf.git ~/esp/esp-idf
cd ~/esp/esp-idf
git checkout 25fe69f946311abdaf9ad56591f25fedbc20ac98
git submodule update --init --recursive
./install.sh esp32
```

### ESP-SDR を取得して差分を当てる

**差分 (パッチ)** は、ソースコードの変更点を書いたファイルである。
[`look/look.patch`](look/look.patch) は ESP-SDR に `LOOK` 命令を追加する。

Windows (PowerShell):

```powershell
git clone https://github.com/ESPARGOS/esp-sdr.git C:\esp\esp-sdr
cd C:\esp\esp-sdr
git checkout 3ab3b65bb62f2d9427ee33c2c3b627427e729294
git submodule update --init --recursive
git apply C:\esp\espectra\firmware\look\look.patch
```

Linux または macOS:

```sh
git clone https://github.com/ESPARGOS/esp-sdr.git ~/esp/esp-sdr
cd ~/esp/esp-sdr
git checkout 3ab3b65bb62f2d9427ee33c2c3b627427e729294
git submodule update --init --recursive
git apply ~/esp/espectra/firmware/look/look.patch
```

`git submodule update` は省略しないこと。ビルドに必要な信号処理ライブラリ (esp-dsp) を取得する。
適用後に `git status --short` を実行すると、`main/common/spectrum.c` と
`main/targets/esp32/receiver.c` が変更されたファイルとして表示されるはずである。

### Windows でビルドする

[`tools/build_look_firmware.ps1`](../tools/build_look_firmware.ps1) がビルドを行う。
3 つのフォルダーは、すべて**絶対パス** (ドライブ文字から始まる完全なパス) で指定する。

```powershell
cd C:\esp\espectra
.\tools\build_look_firmware.ps1 -Sdr C:\esp\esp-sdr -Idf C:\esp\esp-idf -Tools C:\esp\esp-idf-tools
```

| オプション | 指定するフォルダー |
|---|---|
| `-Sdr` | 差分を当てた ESP-SDR |
| `-Idf` | ESP-IDF |
| `-Tools` | ESP-IDF がツールを入れたフォルダー (上の `IDF_TOOLS_PATH`) |

成功すると、`esp_sdr.bin` (本体のプログラム)、`bootloader.bin` (本体を起動する小さなプログラム)、
`partition-table.bin` (フラッシュメモリの区画表) が `firmware\look\` にコピーされる。
これらのファイルは git の管理対象外である。

このスクリプトは、実行した PowerShell ウィンドウの環境設定を書き換える。以降の手順は
**新しいウィンドウを開いて**、`cd C:\esp\espectra` を実行してから進める。

### Linux または macOS でビルドする

これらの OS 向けのスクリプトはない。次のコマンドは **Windows 用スクリプトから書き起こしたもので、
実行して確かめてはいない**。

```sh
cd ~/esp/esp-sdr
. ~/esp/esp-idf/export.sh
export IDF_COMPONENT_MANAGER=0
idf.py -B build-look -DIDF_TARGET=esp32 "-DSDKCONFIG=$PWD/build-look/sdkconfig" "-DSDKCONFIG_DEFAULTS=$PWD/sdkconfig.defaults.esp32;$HOME/esp/espectra/firmware/look/sdkconfig.look" build
```

`idf.py` は ESP-IDF のビルド用コマンドである。ビルドが成功したら、書き込みの手順で使う場所へ
3 つのファイルをコピーする。

```sh
cp build-look/esp_sdr.bin build-look/bootloader/bootloader.bin build-look/partition_table/partition-table.bin ~/esp/espectra/firmware/look/
```

その後、新しい端末を開いて `cd ~/esp/espectra` を実行する。

ESPectra が追加するビルド設定 [`look/sdkconfig.look`](look/sdkconfig.look) により、シリアル通信は
460800 baud (baud は通信速度の単位で、ここでは 1 秒あたりのビット数) で始まる。
理由は [通信速度と CP2102](#通信速度と-cp2102) を参照。

## ボードの内容をバックアップする

ボードに入っているプログラムを二度と使わないと言い切れる場合だけ省略する。
ESPectra のフォルダーで実行する。

```sh
mkdir backup
python -m esptool --chip esp32 --port COM3 read-flash 0 ALL backup/flash-backup.bin
```

フラッシュメモリ全体をファイルにコピーする。数分かかることがある。
書き込んだ後に同じコマンドをもう一度実行しないこと。バックアップが上書きされる。

**注意: このファイルには、以前のプログラムがボードに保存したパスワードなどの認証情報
(Wi-Fi のパスワードなど) が含まれる可能性がある。** 他人に渡したり公開したりしないこと。
`backup/` フォルダーは git の管理対象外である。

## 書き込む

シリアルポートを使っているプログラムを終了してから、ESPectra のフォルダーで次を実行する (1 行)。

```sh
python -m esptool --chip esp32 --port COM3 write-flash 0x1000 firmware/look/bootloader.bin 0x8000 firmware/look/partition-table.bin 0x10000 firmware/look/esp_sdr.bin
```

数値は、各ファイルを書き込むフラッシュメモリ上の位置である。このファームウェアが入っている間、
ボードは Wi-Fi や Bluetooth の通信には使えない。

## 動作を確かめる

PC 側プログラムに必要なものを入れてから、ボードに問い合わせる (ESPectra のフォルダーで実行する)。

```sh
python -m pip install -r requirements.txt
python -c "from ismviz.espsdr import EspSdr; s = EspSdr.connect('COM3'); print(s.chip, 'LOOK' in s.caps, s.port.baudrate); s.close()"
```

`ESP32SDR True 460800` と表示されれば正しい。ボードが応答し、`LOOK` 命令があり、
通信速度が 460800 baud であることを示す。

続いて ESPectra を起動し、<http://127.0.0.1:8765/> を開く。

```sh
python -m ismviz --port COM3
```

画面の上の方に `ESP32SDR` と表示され、グラフが動き始める。起動と同時に記録も始まり、
ファイルは実行したフォルダーの中に作られる ([使い方](../docs/jp/usage.md) を参照)。
ボードを使えない場合、理由は端末ではなく **Web の画面**に ⚠ 印に続けて表示される。

## 元のファームウェアに戻す

バックアップした内容に戻すには、ESPectra のフォルダーで次を実行する。

```sh
python -m esptool --chip esp32 --port COM3 write-flash 0 backup/flash-backup.bin
```

ESPectra の変更を含まない ESP-SDR を入れる場合は、
[改造していない ESP-SDR を使う](#改造していない-esp-sdr-を使う) を参照。

## 困ったとき

| 症状 | 対処 |
|---|---|
| esptool がボードに接続できない | ボードによっては書き込みモードに自動で切り替わらない。**BOOT** ボタンを押したままコマンドを実行し、転送が始まったら離す。ポートを使っているほかのプログラムを終了し、ケーブルがデータ通信に対応しているかも確かめる |
| esptool が `read-flash` や `write-flash` を認識しない | esptool が 5 より古い。`python -m pip install "esptool>=5"` を実行する |
| PowerShell が「スクリプトの実行が無効」と表示する | PowerShell の[実行ポリシー](https://learn.microsoft.com/ja-jp/powershell/module/microsoft.powershell.core/about/about_execution_policies)による制限である。このウィンドウに限って許可するには `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` を実行してから、ビルドをやり直す (ウィンドウを閉じると元に戻る。組織が管理する PC では許可できないことがある) |
| `git apply` が失敗する | ESP-SDR がコミット `3ab3b65` になっているか、差分を適用済みでないかを確かめる |
| ビルドで `esp-dsp` が見つからない | ESP-SDR のフォルダーで `git submodule update --init --recursive` を実行する |
| ビルドで `sdkconfig.defaults.esp32` が見つからない | ビルドスクリプトに相対パスを渡している。絶対パスにする |
| `sdkconfig.look` を変えても反映されない | ESP-SDR の中の `build-look` フォルダーを削除してビルドし直す。作成済みの設定は作り直されない |
| 画面に `no ESP-SDR firmware answering` と表示される | ポート名と、書き込みが成功したかを確かめる。CP2102 のボードでは通信速度 (下記) も確かめる |

### 通信速度と CP2102

**CP2102** は、USB と ESP32 のシリアル端子をつなぐチップで、多くのボードに載っている。
改造していない ESP-SDR は、この通信を 2,000,000 baud で始める。初期型の CP2102 は
この速度に対応できない (上限は約 1,000,000) ため、ボードが応答していないように見える。
ESPectra のビルドが 460800 で始まるのはこのためである。

試験に使ったボード (ESP32-D0WDQ6 と CP2102) での測定では、460800 baud で 4096 サンプルの取り込みが
40 回中 40 回成功した。動作中に 1000000 へ切り替えると通信できなくなった (ボードをリセットすれば戻る)。

**`ismviz` の `--baud` は指定しないこと。** 指定しなければ、2000000、460800、1000000、921600 を
順に試してボードを見つける。

## 既知の不具合

- ビルドスクリプトの `-Sdr`、`-Idf`、`-Tools` は、既定値や相対パスのままではビルドできない。
  必ず 3 つとも絶対パスで指定する (ESP-IDF のビルド定義を読んで判断したもので、失敗の再現はしていない)。
  また、設定済みの `IDF_TOOLS_PATH` は `-Tools` の値で上書きされる。
- `ismviz --baud` に指定できるのは `1000000` か `2000000` だけで、460800 は選べない。
  指定を省いた場合の自動検出では 460800 も見つかる。

## 改造していない ESP-SDR を使う

PC 側プログラムは、`LOOK` 命令のない公開版の ESP-SDR でも動く。ESP-IDF は不要だが、
ボードが観測できる回数は大きく減る (毎秒約 320 回に対して約 20 回)。

CP2102 のボードでは、公開版のプログラムをより低い速度で始まるように書き換える必要がある。
これには [`tools/patch_baud.py`](../tools/patch_baud.py) を使う。

1. ESPectra のフォルダーに `firmware/upstream` フォルダーを作り、次の 3 ファイルをダウンロードして入れる
   (「upstream」は元の ESP-SDR プロジェクトを指す)。ESP-SDR の
   [Web フラッシャー](https://espargos.net/espsdr/app/flash.html) 向けに公開されているファイルである。
   - <https://espargos.net/espsdr/app/firmware/esp32/0-bootloader.bin>
   - <https://espargos.net/espsdr/app/firmware/esp32/1-partition-table.bin>
   - <https://espargos.net/espsdr/app/firmware/esp32/2-esp_sdr.bin>
2. 各ファイルの SHA-256 ハッシュ値 (内容の指紋にあたる値) を、
   [`manifest.json`](manifest.json) の `esp32` の項目と比べる。PowerShell では `Get-FileHash <ファイル>`、
   Linux では `sha256sum <ファイル>`、macOS では `shasum -a 256 <ファイル>` で求める。
3. 起動時の速度を書き換える。

   ```sh
   python tools/patch_baud.py firmware/upstream/2-esp_sdr.bin firmware/upstream/esp_sdr-460800.bin --baud 460800
   ```

4. まだであれば先に [ボードの内容をバックアップする](#ボードの内容をバックアップする) を行い、
   それから 3 つとも書き込む。

   ```sh
   python -m esptool --chip esp32 --port COM3 write-flash 0x1000 firmware/upstream/0-bootloader.bin 0x8000 firmware/upstream/1-partition-table.bin 0x10000 firmware/upstream/esp_sdr-460800.bin
   ```

`patch_baud.py` の注意点は次のとおりである。

- `--baud 460800` を必ず指定する。省略時の値は 921600 である。
- 受け付けるのは、SHA-256 ハッシュ値で特定した公開版 1 つだけである。ESP-SDR がファイルを更新すると、
  このスクリプトは受け付けない。
- 起動時の速度に加えて、プログラムのほかの部分も使っている 2,000,000 という値を書き換える。
  それがほかの動作に与える影響は確認していない。上記のようにソースからビルドすれば、この問題はない。

## ビルド済みファームウェアを配布しない理由

このリポジトリに含めるのは、ESP-SDR への変更点である `look/look.patch` と `look/sdkconfig.look` だけである。

- ESP-SDR のライセンスは GPL-3.0-or-later である。ビルド済みファイルを配布する場合は、
  そのファイルを作ったソースコードそのものも提供する必要がある。コミットを固定して差分を添える形は、
  そのソースコードにあたり、中身も確認しやすい。
- リポジトリに置いたビルド済みファイルは、古くなっても気づきにくい。
  コミットを指定した差分なら、適用できるか、失敗してそれと分かるかのどちらかになる。
- 電波を扱う機器に何を書き込むのかを、利用者自身が確認できる。

## manifest.json について

[`manifest.json`](manifest.json) は、ESP-SDR が Web フラッシャー向けに公開している一覧
<https://espargos.net/espsdr/app/firmware/manifest.json> の写しである。
2026-12-27 に比較した時点で公開ファイルと一致していた。コミット `3ab3b65` のビルドについて、
チップの種類ごとにファイル名、書き込み位置、サイズ、SHA-256 と MD5 のハッシュ値、フラッシュの設定を記録している。
ファームウェアのファイルそのものは含まない。

ESP-SDR からダウンロードしたファイルの確認に使う。`tools/patch_baud.py` はこのハッシュ値の 1 つを
前提にしている。自分でビルドしたファイルとは一致しない。

## ライセンス

ファームウェアは [ESP-SDR](https://github.com/ESPARGOS/esp-sdr) (GPL-3.0-or-later) の改変版であり、
`look/look.patch` も GPL-3.0-or-later である。[LICENSE](../LICENSE) を参照。
PC 側プログラム (`ismviz/`) は、シリアル通信でファームウェアとやり取りする別のプログラムである。
