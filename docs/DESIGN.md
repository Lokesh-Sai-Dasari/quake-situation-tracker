# Design

## Problem

Someone responsible for people in an area wants one screen that answers three questions about earthquakes worldwide: where is something happening right now, which of those places is getting worse, and how many strong aftershocks should we expect over the coming week. The data is public and real-time (the USGS ComCat catalog, updated within minutes), but it arrives as a flat list of individual events. The tool turns that list into a short list of "situations", each with a growth flag and a forecast, and it shows how much the forecast can be trusted by scoring it on five years of past earthquakes.

## Requirements

- Uses only open data with no key: the USGS FDSN event service.
- Produces a single HTML file that can be opened offline (apart from map tiles) or emailed, plus a JSON file for other tools.
- Can replay any past moment (`--as-of`), so the same code path that runs live can be checked against history.
- The forecast reports an expected count and a 90% range, and its accuracy is measured on years it was not fit on.
- Runs on a laptop in minutes; no database, no server.

## Architecture

```mermaid
flowchart LR
    subgraph Source
        U[USGS FDSN event API<br/>earthquake.usgs.gov]
    end
    subgraph quaketrack
        F[usgs.py<br/>fetch + monthly cache]
        C[situations.py<br/>space-time clustering<br/>growth flag]
        O[omori.py<br/>Reasenberg-Jones model<br/>first-day update]
        B[backtest.py<br/>mainshock selection<br/>fit on 2020-22, score 2023-24]
        R[report.py<br/>single-file Leaflet map]
    end
    U --> F
    F -->|last N days, M2.5+| C
    F -->|2020-2024, M4+| B
    B -->|params.json| O
    O --> C
    C --> R
    C --> J[(situations.json)]
    R --> H[(report.html)]
    B --> M[(backtest_full.md<br/>per_mainshock_full.csv)]
```

`run.py` is the only entry point. `track` runs the top path (fetch, cluster, forecast, write the map); `backtest` runs the bottom path and saves the fitted parameters that `track` then uses. If no backtest has been run, `track` falls back to `quaketrack/default_params.json`, the parameters from the run recorded in `RESULTS.md`.

## Key decisions

**Clustering.** Two quakes are linked when they are less than 72 hours apart and closer than the Gardner-Knopoff aftershock radius of the larger one (about 53 km at M6, 70 km at M7, never less than 30 km). Linked quakes form one cluster by single linkage (union-find). This needs no preset number of clusters, which matters because on a quiet day there are none, and it lets a sequence spread along a fault as it grows. A cluster with at least three quakes is a situation.

**Growth flag.** A situation is *growing* when it had at least three quakes in the last 24 hours and either that is at least double its earlier daily rate or its largest quake is less than a day old. Aftershock sequences always decay, so a rising count or a new largest event is the thing worth a human's attention.

**Forecast model.** The rate of M4+ aftershocks t days after a mainshock is `K (t + c)^-p` (the modified Omori law in Reasenberg and Jones form). p and c are fit once by pooled maximum likelihood on all training sequences; conditioning on each sequence's count removes its productivity from that fit. A generic productivity `log10 K0 = a + alpha (M - 4)` is fit by Poisson regression. For a live sequence, K starts from a gamma prior centred on K0 and is updated with the count actually seen so far. That gives a negative-binomial forecast, so the 90% range widens naturally for unusual sequences. The prior's strength is picked on the training years only.

**Why update on the first day.** Global M4 detection is uneven: a sequence in Japan or Chile records many small aftershocks that the same quake in a remote ocean ridge would not. A single global productivity cannot know that, but the first day's count already reflects both the sequence's real productivity and how well the region is monitored.

**Mainshocks.** Every M6+ event that was not preceded, in the 30 days before, by an equal or larger quake whose aftershock zone it falls inside. Aftershock counts are M4+ events inside the mainshock's Gardner-Knopoff radius. Forecasts are issued 24 hours after the mainshock and scored on days 1 to 8.

**Evaluation.** Parameters are fit on 2020-2022 and frozen; 2023-2024 are scored. Two baselines: the naive "same as the first day, every day for a week" (persistence), and the generic decay curve that ignores the first day. Errors are reported in counts and in log10(N+1), since counts range from 0 to several hundred and a miss of 10 means something very different for a quiet sequence than for a busy one.

## Limitations

- The catalog is incomplete for M4 in poorly instrumented regions and in the first hours after big quakes. The first-day update absorbs part of this, but forecast counts are "M4+ that USGS will list", not true counts.
- A large later quake (a doublet, as in Turkey in February 2023) starts its own sequence. The model does not forecast that; it shows up as a miss.
- The growth flag uses fixed thresholds chosen by judgement, not fit to data.
- The live map depends on the unpkg CDN and OpenStreetMap tiles.
