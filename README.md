# Earthquake situation tracker

The US Geological Survey publishes every earthquake it records worldwide within minutes, free and without a key. As a raw feed that is hundreds of separate events a week. This tool turns it into a short list of **developing situations** on a map: places where quakes are clustering, which of them are getting worse, and, after a big quake, **how many strong aftershocks to expect over the next week**, with a range. Because a forecast is only useful if you know how far to trust it, the repo also scores that forecast on every M6+ earthquake of 2023 and 2024 after fitting it only on 2020 to 2022.

## What it does

1. **Groups quakes into situations.** Two quakes are linked if they are less than 72 hours apart and inside the typical aftershock zone of the bigger one (about 53 km for an M6, 70 km for an M7). Linked quakes form a cluster; three or more is a situation.
2. **Flags the growing ones.** A situation is *growing* when the last 24 hours had at least three quakes and either double its earlier daily rate or a new largest quake.
3. **Forecasts aftershocks.** For an M6+ quake it predicts the number of M4+ aftershocks in the next 7 days. Aftershocks die off roughly as `(t + c)^-p` (the Omori law); the overall level for a quake of that size comes from past sequences and is then corrected with what this sequence has actually done so far. The output is an expected count and a 90% range.
4. **Writes a report.** `out/report.html` is one self-contained file: a Leaflet map (loaded from a CDN) with every quake coloured by situation, and a side list with each situation's size, growth and forecast. `out/situations.json` holds the same data for other tools.

The design, an architecture diagram and the reasoning behind each choice are in [docs/DESIGN.md](docs/DESIGN.md).

## Run it

```
pip install -r requirements.txt
pytest -q
python run.py --smoke                         # small backtest + a replay of 7 Feb 2023 (Turkey), about 1 min
python run.py track                           # live: the last 7 days -> out/report.html
python run.py track --as-of 2024-01-02T12:00  # replay any past moment
python run.py backtest                        # fit 2020-2022, score 2023-2024 (downloads ~80k quakes once)
```

`track` takes `--days` (default 7) and `--min-mag` (default 2.5). It uses the parameters from your last `backtest`, or the ones shipped in `quaketrack/default_params.json` (from the run in RESULTS.md).

A CI file is in `ci/github-actions.yml`. Copy it to `.github/workflows/` to enable it.

## Results

From [RESULTS.md](RESULTS.md): 212 held-out M6+ mainshocks (2023 to 2024), forecast made 24 hours after each, scored on the next 7 days.

| method | average miss (aftershocks) | within a factor of 2 | 90% range contains the truth |
|---|---|---|---|
| Naive: first day's count repeated for a week | 50.9 | 44% | n/a |
| Generic decay curve, ignores the first day | 7.2 | 30% | 95% |
| Decay curve updated with the first day (this repo) | **3.1** | **72%** | 88% |

The naive guess fails because aftershocks calm down fast; the generic curve fails because the same size of quake leaves very different numbers of recorded aftershocks in different regions. The first day's count carries both pieces of information.

## Layout

```
run.py                   command line (track / backtest / --smoke)
quaketrack/usgs.py       USGS API client with a monthly on-disk cache
quaketrack/situations.py clustering and growth flag
quaketrack/omori.py      aftershock model, fitting, forecast ranges
quaketrack/backtest.py   mainshock selection, train/test scoring
quaketrack/report.py     single-file HTML map
docs/DESIGN.md           requirements, architecture diagram, decisions, limits
tests/                   12 offline tests (no network)
```

## Data

U.S. Geological Survey, ComCat earthquake catalog, via the FDSN event web service (https://earthquake.usgs.gov/fdsnws/event/1/). Public domain. Downloaded at run time and not redistributed here.

Built with AI pair-programming (Claude Code); I reviewed and ran it.

## License

MIT
