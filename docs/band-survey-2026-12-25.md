---
title: Band survey log
---

# Band survey log

[日本語](jp/band-survey-2026-12-25.md) · [Documentation index](index.md)

This is a lab log: a chronological record, from 2026-12-25 to 27, of how far outside 2.4 GHz an original ESP32 can
receive real signals. **Later sections correct earlier ones**, so do not take a single section as the conclusion. The
current conclusions are on [What can be received](measurements.md). Notes marked **Current status (2026-12-27)** show
where a section no longer matches the program or those conclusions.

## Terms used in this log

| Term | Meaning |
|---|---|
| Snapshot | One very short reception |
| LOOK mode | Receiving with the modified firmware, which sends the spectrum of each snapshot |
| FFT | The calculation that splits a short stretch of signal into its strength at each frequency (the spectrum) |
| Cell, bin | A slice of frequency. A bin is one output of the chip's spectrum calculation; a cell is the 0.5 MHz slice the program counts in |
| floor | In the gain sweep: the median bin value, taken as the background noise level |
| occmax / occMax | The largest occupancy of any cell. Occupancy is the share of snapshots above floor + 8 dB |
| floorMed, avgMed | In the full-band sweep: the middle value (median), across cells, of the noise floor and of the average level. The sweep script is not in the repository, so this reading follows from the names |
| max | The strongest level seen |
| dBFS | Level relative to the largest value the receiver can represent; not calibrated |
| gain | Receiver amplification, as a step number of the chip |
| dwell | Two meanings: in "dwell 4", the number of back-to-back captures merged into one snapshot; a duration in seconds elsewhere |
| B1, B3, ... | LTE (4G mobile) frequency band numbers. DL (downlink) is tower to phone, UL (uplink) phone to tower |
| DECT | The radio standard used by cordless phones |
| Spur | A false signal made by the board itself |
| Alias, image | A copy of a signal appearing at a frequency where it is not |
| NTN | Non-terrestrial network: here, direct satellite-to-phone service |

Operator labels: DCM = NTT Docomo, KDD = KDDI (au), SBM = SoftBank. WCP marks another Japanese
allocation, at 2545–2575 MHz in band 41.

## Gain sweep (night of 2026-12-25)

**Question.** The front end of the original ESP32 is designed for 2.4 GHz, but it can be tuned outside that band. How
far do real signals remain visible, and at what gain?

**Method.** LOOK mode (256-point FFT, dwell 4, 80 million samples per second, 50 MHz analog bandwidth, which is the
width of the receive filter), 100 ms × 3 at the centre of each band.

| Band | Centre MHz | gain 20 floor/occmax | gain 40 floor/occmax | gain 60 | gain 81 |
|---|---|---|---|---|---|
| LTE B8 UL | 897 | -67.3 / 0.7% | -67.3 / 1.5% | floor rises | compression |
| LTE B8 DL | 942 | -67.3 / 0.7% | -66.3 / 0.7% | floor rises | compression |
| LTE B3 UL | 1747 | -65.3 / 0.7% | -63.8 / **43%** | compression region | compression |
| LTE B3 DL | 1842 | -66.3 / 0% | -62.8 / **61%** | compression region | compression |
| DECT | 1900 | -67.3 / 27% (1880 spur) | -65.8 / 39% | saturation | saturation |
| LTE B1 UL | 1950 | -66.8 / 2.2% | -66.3 / 1.5% | spur at 1960 | compression |
| LTE B1 DL | 2140 | -65.8 / 36% (2120 spur) | -62.3 / **38%** | compression region | compression |
| LTE B40 | 2350 | -61.3 / 3% (2360 spur) | -58.3 / 24% | compression region | compression |
| Wi-Fi | 2437 | -59.3 / 5.3% | -55.8 / 30% | saturation | saturation |
| LTE B41 | 2593 | -63.8 / 0.7% | -62.3 / 22% | compression region | compression |
| LTE B42 | 3500 | -67.3 / 0.7% | -67.3 / 0.7% | nothing | compression |

**Findings.**

- How the floor rises (B3 DL): +3.5 dB from gain 20 to 40, +14 dB from 40 to 60, +21 dB from 60 to 81.
- **A gain of about 40 works best.** From 60 upward the receiver is overloaded (compression), which lifts the floor
  itself, and the maximum stops at +1.7 dBFS. Occupancy loses its meaning.
- Gain 20 is enough for the Wi-Fi band, 20–40 suits DECT and 40 suits LTE. The best gain differs by band.

> **Current status (2026-12-27).** The program's preset gains do not all follow these recommendations: 2.4 GHz 20, DECT 25, B1 and B3
> downlink 35, B1 and B3 uplink 40, B40 and B41 40, B8 and B42 50. The default patrol switches between three gains
> around each preset. The figures above were also taken before the tuning change of 2026-12-26 (see "The sensitivity
> window").

## Telling real signals from false ones

**Method.** Move the tuning, narrow the analog bandwidth to 12 MHz, or change the sample rate, and see whether a signal
stays at the same frequency.

- **Real:** the DECT carrier on the grid 1895.616 + 1.728k MHz (found at 1902.528, then at 1895.616 after a restart,
  as dynamic channel selection would do); LTE B1 DL 2136–2149 MHz; LTE B3 DL 1830–1844 MHz; LTE B3 UL 1758–1779 MHz.
  All of these stay at the same absolute frequency when the tuning is shifted by ±10 MHz and when the analog bandwidth
  is narrowed to 12 MHz. B1 DL also appeared in the same place at 40 million samples per second.
- **Alias:** the blob near 2571 MHz in B41 moved to 2602 MHz when the sample rate was changed.
- **Spurs:** harmonics of the board's 40 MHz crystal at 1880 / 1920 / 1960 / 2120 / 2360 MHz. Raising the gain pins
  their occupancy at 100%. Those falling inside a band are left out of occupancy. The single bin at 2337.5 MHz in B40
  also disappears under a tuning offset, so it is treated as a spur.
- **Nothing there:** B8 UL/DL, B42, B1 UL (apart from the 1960 spur). The tuning command (`FREQ`) being accepted is not
  the same as the chip actually locking to that frequency and receiving. A flat floor alone is not evidence of
  reception: a band where the constant transmissions of LTE towers are invisible is a band that is cut off.

> **Current status (2026-12-27).** The program leaves out 2440 MHz in the 2.4 GHz band, and every multiple of 40 MHz
> that falls inside another band. The 2337.5 MHz bin is not one of them and is still counted.

DECT at 1.9 GHz is about 7.5 dB less sensitive, judged from the floor. The occupancy of an idle base station is about
1.3–4.2% (it sends in one of 24 time slots, so the theoretical ceiling is 4.17%), and during a call it rose to a
1-minute average of 5.39%, maximum 12.5%.

## Microwave oven (for reference)

Against a nominal 2450 MHz, the peak wandered over 2462–2483 MHz and reached +1.7 dBFS (LOOK mode cannot detect
clipping, but this is the saturation region). Channel utilization of Wi-Fi ch8–13 was 43–47%, while the occupancy of a
single cell reached at most 19%. Because it pulses with the mains cycle and sweeps in frequency, its signature is that
it hits somewhere within a 20 MHz width without keeping any particular cell occupied for long.

## What the per-band gain implies

- Since the best gain differs by band, one board covering all bands is necessarily a compromise.
- One ESP32 per band, each staying on its band, would allow both gain and tuning to be fixed. It would also remove the
  blind spot of switching bands (Wi-Fi is not recorded while other bands are observed). The recorded data is already
  separated by band.

> **Current status (2026-12-27).** The program drives one board and has no function for combining several. It eases the
> gain compromise by switching between three gains during each visit.

## The shape of B3 (late night, 2026-12-25)

**Question.** The guard band (the unused gap) next to a neighbouring carrier was not visible in B3. Is the frequency
axis shifted?

**Finding.** The frequency axis is not shifted.

- The DECT carrier appears exactly in the 1895.616 MHz cell. The B1 DL blocks match the allocations: KDD 2111–2128 /
  DCM 2135–2149 (equivalent to a 15 MHz channel) / SBM 2151–2168. The floor of the empty B42 band is flat within ±1 dB
  (no sensitivity ripple where one tuning meets the next).
- B3 DL (gain 32, average): raised over 1813–1830, a valley at 1831–1837, raised over 1838–1848, weakly raised over
  1849–1859, nothing at 1860–1880. B3 UL has corresponding valleys, offset by the 95 MHz spacing between uplink and
  downlink (1736–1741, 1767–1772).
- The gaps therefore appear not at the allocation boundaries (1825/1845/1860). This was read as real channel
  boundaries: operators need not fill an allocation with a single channel, so the allocation markers and the shape of
  the humps need not coincide.
- The DL at 1860–1880 MHz is invisible while the paired UL at 1773–1784 MHz is strong: most likely only the
  transmissions of nearby phones are being seen.
- At the preset gain of 40, compression fattens the blocks and fills in the valleys, compared with gain 32. Occupancy
  is distorted by bleeding into adjacent blocks. Sensitivity and fidelity of shape trade against each other.
- B41: the even rise over 2496–2550 MHz is very likely an alias of the Wi-Fi band (tuned to 2518 MHz, the 2.4 GHz band
  lies 35–118 MHz below and folds back at ±40 MHz). The only thing that looks like a real signal is the WCP hump at
  2545–2575 MHz. The lower half of B41 is not evidence of anything real.

> **Current status (2026-12-27).** The reading of the valleys as channel boundaries is wrong: the section "The
> sensitivity window" below shows that they came from the receiver. The B3 downlink preset is now 35. Whether B3 is
> displayed at the correct frequencies is treated as [unverified](measurements.md).

## Comparison with a phone's cell monitor (2026-12-26)

The cell monitor of a mobile phone reports the centre frequency and width of the channels it sees. Compared with those:

- A channel centred at **1815.0 MHz, 20 MHz wide**, fills the whole KDD allocation 1805–1825. Yet the ESP32 hump spans
  1813–1830, with the left part (1805–1812) sunk. That region lies 15–22 MHz below the tuning centre of 1827 MHz, where
  sensitivity tilts down (attributed at the time to the roll-off of the receive filters): a flat signal multiplied by a
  tilted sensitivity gives the shape of the hump. Whether the rise at 1825–1830 is a separate channel or a copy or
  spill-over of the 1815 MHz one is undetermined.
- A channel centred at **1852.5 MHz, 15 MHz wide** (1845–1860), matches the weak hump at 1849–1859. The phone showed
  it about as strong as the 1815 MHz channel, but on the ESP32 it looks a few dB weaker (a sensitivity difference
  between tunings).
- **B8:** a strong 10 MHz wide cell at 955.0 MHz, yet nothing is visible on the ESP32. The lack of sensitivity around
  900 MHz is decisive, and B8 UL/DL can be dropped from the patrol.
- **B19** (875–890 MHz, centre 882.5 MHz, 15 MHz wide): despite a strong downlink at 880–890, which overlaps the B8 UL
  range of the program (880–915), the ESP32 shows no response. This confirms the lack of low-band sensitivity.
- Weak signals at **3490.1 MHz** (B42) and **1870 MHz** (1860–1880) are consistent with nothing being visible in B42.

**Lesson.** The loss of sensitivity towards the edges of a tuning (±22 MHz) distorts the shape of humps, particularly
where an allocation boundary falls at the edge. A calibration of the tilt could be estimated by assuming that the
20 MHz channel is flat; no such calibration is applied.

> **Current status (2026-12-27).** The tilt is better explained by the next section. B8 UL and DL have not been
> removed: the default patrol still visits them, as well as B42.

## The sensitivity window (late night, 2026-12-26)

**Question.** What causes the sharp cut-off at 1812 MHz?

**Method.** A single tuning was moved from 1810 to 1840 MHz in 5 MHz steps.

**Finding.** The valley did not stay at a real frequency; it **always followed along at 4–9 MHz above the centre**.
Sensitivity holds only in a window from 14 MHz below to 3 MHz above the centre. From +4 to +9 MHz there is a notch, and
beyond +10 MHz what appears is mainly an image of what is inside the window. The 2.4 GHz band, which the chip is
designed for, did not show this notch. The earlier assumption of a flat usable width of 44 MHz was therefore wrong, and
humps, valleys and occupancy near band edges and tuning boundaries were badly distorted. The B3 cliff at 1812 MHz, the
valley at 1831–1835 and the corresponding uplink valleys are all this effect.

**Correction.** For the DECT and LTE bands, the tunings are now placed so that these windows (−14 to +3 MHz) cover the
band (B3 has five tunings centred at 1819/1834/1848/1862/1877 MHz; DECT is centred at 1906 MHz). The Wi-Fi band is
unchanged. After the correction, B3 DL has a shape consistent with the allocations: almost flat over 1805–1843 (the KDD
20 MHz and the adjacent allocation without a gap), a drop at 1844, the SBM 15 MHz weak, and almost nothing beyond 1860.
The uplink is also almost flat over the whole range. More tunings mean fewer snapshots per cell, but removing the bias
comes first. In earlier records (night of 2026-12-25 to late night on the 26th), cells outside the window are
underestimated.

## Full-band sweep: practical upper and lower limits (late night, 2026-12-26)

**Question.** Over what range of tuning frequencies is the receiver alive?

**Method.** A temporary band of one tuning (centre ±22 MHz, gain 30, 4 seconds each), with centres at 80 MHz and from
100 to 6000 MHz in 100 MHz steps, and 50 MHz steps near the boundaries. The indicators are floorMed / avgMed / max /
occMax. These are raw shapes that include the distortion of the sensitivity window, not a calibration of absolute
sensitivity.

- The tuning command was accepted from 100 to 6000 MHz, but returned an error at 80 MHz. Acceptance is not reception:
  most of the accepted range gave a "dead flat floor" (floorMed about −68, avgMed about −65.5, occMax under 1%, max
  about −56).
- **Lower limit:** up to a centre of 1000 MHz it is dead flat, with no response even where strong real signals from FM
  radio, terrestrial digital TV and B8 should exist. At 1050 MHz it jumps to avgMed −63.7, occMax 13.3%, and from 1100
  to 1800 MHz a raised plateau continues with avgMed around −63, occMax 13–24% and max about −50 (near 17 MHz above the
  centre). The boundary between 1000 and 1050 MHz is so sharp that it looks more like the lower limit of the tuning
  circuit (PLL lock) than a gradual antenna mismatch. The plateau from 1.1 to 1.6 GHz, however, is noise-like energy,
  uniform over the whole width, and does not prove that real signals are received (it shows that the receiver is alive
  and images are folding in). At 1400 MHz: −63 to −65 inside the window, a notch of −66 at +4 to +8 MHz, and −62 to −63
  in the image region +10 to +20 MHz, stronger than inside the window.
- **Real signals shown so far** are as before: B3 UL/DL (1.71–1.88 GHz), DECT 1.9 GHz (max −0.9), B1 DL
  2.11–2.17 GHz (occMax 8.0%), and Wi-Fi/BLE (Bluetooth Low Energy) at 2.4 GHz (at centre 2450, avgMed −43.5, max −9.3
  at 2436). A centre of 2000 MHz gives floorMed −69.8 / avgMed −67.0, below the dead flat floor, so a band that is
  "alive and quiet" can be told apart from a dead one.
- **Upper limit:** it stays alive up to a centre of 2500 (occMax 37.3%, max −22.8 at 2480, which is BLE channel 39) and
  2550 (occMax 30.5%, max −45.3 at 2559; possibly the B41 WCP 2545–2575, but the peak is in the image region and
  unproven). At 2600 and 2650 MHz it returns to the dead flat floor, and 2700–6000 MHz is flat throughout. 5 GHz Wi-Fi
  (5.18–5.825 GHz) is invisible, consistent with the lack of response in B42 at 3.5 GHz.

**Conclusion.** The receiver is alive over roughly 1.05–2.55 GHz. The practical range, where signals were seen, is
1.7–2.5 GHz. Below 1 GHz and above 2.6 GHz it does not receive, even though the tuning command is accepted. This was
measured at gain 30, at night, with a 2.4 GHz antenna printed on the board, so the boundaries may move somewhat with
conditions, but a sharp cut-off within 50 MHz at both ends is hard to explain by conditions alone.

> **Current status (2026-12-27).** Two points are less settled than written here. The frequencies shown for B3 are
> treated as unverified. And the upstream firmware project reports that with a test tone the ESP32 received from 1850 to
> 2850 MHz and nothing was received at 1500–1800 MHz, which does not match the limits above
> ([ESP-SDR, rx-controls.md](https://github.com/ESPARGOS/esp-sdr/blob/3ab3b65bb62f2d9427ee33c2c3b627427e729294/docs/rx-controls.md)).
> The program's hourly wideband scan still covers 0.9–3.6 GHz.

## Addendum 2026-12-27: the lower 5 MHz of B1 and the satellite (NTN) reservation

- In the B1 DL profile from recorded waterfall rows (gain 35/40, median), 2130–2135 MHz within the DCM allocation
  2130–2150 is a notch at about −62 dBFS, roughly 9 dB below both neighbours (about −53). The signal occupies only the
  15 MHz from 2135 to 2150.
- This corresponds to the practice of reserving the lower 5 MHz of each operator's B1 allocation for direct satellite
  communication (Starlink Direct). Docomo uses 15 MHz on the ground nationwide, except for some places such as indoors,
  and does not overlap the satellite range (1940–1945 UL / 2130–2135 DL). KDDI (1920–1925 UL / 2110–2115 DL) and
  SoftBank (1975–1980 UL / 2165–2170 DL) keep using 20 MHz on the ground, overlapping it (with limits on the uplink),
  so no notch appears at 2110–2115 or 2165–2170. This is consistent with the observation.
- The program shows these ranges as a marker group, 「衛星ダイレクト (NTN)」 (satellite direct), drawn dashed and pale.

> **Current status (2026-12-27).** The SoftBank ranges listed here, which the markers also use, are the upper 5 MHz of
> the SoftBank allocation (1960–1980 / 2150–2170), not the lower 5 MHz. Which is right has not been checked.
