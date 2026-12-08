# Results

Real run, 8 December 2026, on a Windows 11 laptop (11th-generation Intel Core CPU, "Intel64 Family 6 Model 141"; no GPU used). Python 3.12.4. Data: the USGS ComCat catalog downloaded through the public FDSN event API at run time (79,174 M4+ earthquakes, December 2019 to January 2025). The download takes about 30 s the first time; the backtest itself takes a few seconds.

```
pip install -r requirements.txt
pytest -q                  # 12 passed
python run.py --smoke      # SMOKE OK
python run.py backtest     # numbers below, written to out/backtest_full.md
```

## Aftershock forecast, held-out years

The model was fit on the 368 M6+ mainshocks of 2020 to 2022 and then frozen. It was scored on all 212 M6+ mainshocks of 2023 and 2024. Each forecast was made 24 hours after the mainshock, using only those 24 hours, and predicts the number of M4+ aftershocks in the following 7 days.

Fitted on train only: p = 0.92, c = 0.041 d, log10 K0 = -1.35 + 0.68(M - 4), prior shape = 0.5.

### Overall (212 mainshocks)

| method | MAE (count) | median abs error | MAE log10(N+1) | within 2x | 90% range covers |
|---|---|---|---|---|---|
| Naive: first day's count repeated for 7 days | 50.948 | 6.000 | 0.574 | 0.443 | n/a |
| Generic decay curve (ignores the first day) | 7.174 | 3.203 | 0.483 | 0.302 | 0.953 |
| Decay curve updated with the first day (this repo) | 3.075 | 0.761 | 0.223 | 0.722 | 0.882 |

### By mainshock size

| band | n | method | MAE (count) | median abs error | MAE log10(N+1) | within 2x | 90% range covers |
|---|---|---|---|---|---|---|---|
| M6-6.5 | 138 | Naive: first day's count repeated for 7 days | 17.428 | 1.000 | 0.475 | 0.543 | n/a |
| M6-6.5 | 138 | Generic decay curve (ignores the first day) | 3.902 | 2.737 | 0.471 | 0.283 | 0.964 |
| M6-6.5 | 138 | Decay curve updated with the first day (this repo) | 2.109 | 0.417 | 0.210 | 0.746 | 0.928 |
| M6.5-7 | 47 | Naive: first day's count repeated for 7 days | 44.638 | 11.000 | 0.706 | 0.319 | n/a |
| M6.5-7 | 47 | Generic decay curve (ignores the first day) | 6.136 | 4.235 | 0.486 | 0.340 | 0.957 |
| M6.5-7 | 47 | Decay curve updated with the first day (this repo) | 2.709 | 1.625 | 0.273 | 0.638 | 0.830 |
| M7+ | 27 | Naive: first day's count repeated for 7 days | 233.259 | 76.000 | 0.851 | 0.148 | n/a |
| M7+ | 27 | Generic decay curve (ignores the first day) | 25.704 | 12.203 | 0.540 | 0.333 | 0.889 |
| M7+ | 27 | Decay curve updated with the first day (this repo) | 8.651 | 2.446 | 0.197 | 0.741 | 0.741 |


**In plain words.** Repeating the first day's count for a week (the naive baseline) misses by 51 aftershocks on average, because aftershock activity falls off quickly; it is 17 times worse than the model. A decay curve that ignores the first day misses by 7.2 and is within a factor of two only 30% of the time, because the same size of earthquake produces very different numbers of recorded aftershocks in different places. Updating the curve with the first day's count cuts the average miss to 3.1 and lands within a factor of two 72% of the time. Its 90% range contained the real count 88% of the time, so the ranges are close to honest, though a little narrow for the largest quakes (74% for M7+).

## Examples from the test years (M7.4 and larger)

| mainshock | M | M4+ in first 24 h | naive | generic | this repo (90% range) | actual, days 1 to 8 |
|---|---|---|---|---|---|---|
| Kahramanmaras, Turkey, 6 Feb 2023 | 7.8 | 80 | 560 | 40 | 62 (46 to 80) | 45 |
| Loyalty Islands, 19 May 2023 | 7.7 | 133 | 931 | 34 | 103 (82 to 126) | 96 |
| Mindanao, Philippines, 2 Dec 2023 | 7.6 | 293 | 2051 | 29 | 226 (194 to 260) | 237 |
| Noto Peninsula, Japan, 1 Jan 2024 | 7.5 | 65 | 455 | 25 | 50 (36 to 67) | 34 |
| Hualien, Taiwan, 2 Apr 2024 | 7.4 | 113 | 791 | 21 | 87 (67 to 108) | 54 |

The full per-mainshock table is written to `out/per_mainshock_full.csv`.

## Situation tracker

`python run.py track` on 8 December 2026 (last 7 days, M2.5+): 615 earthquakes grouped into 23 situations, 1 flagged as growing (a small swarm near Manhattan Beach, California). `python run.py track --as-of 2024-01-02T12:00` replays the day after the Noto earthquake: 563 earthquakes, 29 situations, and the Noto sequence listed with a forecast of 46.9 M4+ aftershocks in the next 7 days (90% range 33 to 62).
