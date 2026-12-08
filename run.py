"""Earthquake situation tracker.

    python run.py track                     # live: last 7 days of USGS quakes -> out/report.html
    python run.py track --as-of 2023-02-08  # replay a past moment
    python run.py backtest                  # fit on 2020-2022, score on 2023-2024 -> out/
    python run.py --smoke                   # tiny version of both (a few minutes of downloads)
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from quaketrack import usgs
from quaketrack.backtest import build_sequences, find_mainshocks, fit, score
from quaketrack.omori import Forecaster
from quaketrack.report import write_report
from quaketrack.situations import situations

OUT = Path("out")
DEFAULT_PARAMS = Path(__file__).parent / "quaketrack" / "default_params.json"


def md_table(df: pd.DataFrame) -> str:
    def cell(v):
        if isinstance(v, float):
            return "n/a" if v != v else f"{v:.3f}"
        return str(v)
    rows = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    rows += ["| " + " | ".join(cell(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def utc(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def load_forecaster() -> Forecaster:
    for p in (OUT / "params.json", DEFAULT_PARAMS):
        if p.exists():
            return Forecaster.load(p)
    return Forecaster()


def cmd_track(as_of: str | None, days: float, min_mag: float, out: Path) -> list[dict]:
    now = datetime.now(timezone.utc) if as_of is None else utc(as_of)
    start = now - timedelta(days=days)
    events = usgs.fetch(start, now, min_mag)
    ev, sits = situations(events, usgs.naive(now), forecaster=load_forecaster())
    write_report(out, ev, sits, usgs.naive(now), days, min_mag)
    (out.parent / "situations.json").write_text(json.dumps(sits, indent=2))
    print(f"{len(ev)} quakes, {len(sits)} situations, {sum(s['growing'] for s in sits)} growing -> {out}")
    for s in sits[:8]:
        line = f"  {'GROWING ' if s['growing'] else '        '}M{s['max_mag']:.1f} {s['place']}: {s['n']} quakes, {s['n_last24h']} in last 24 h"
        if "forecast" in s:
            f = s["forecast"]
            line += f"; forecast {f['next7d_mean']} M4+ next 7 d (90%: {f['next7d_90'][0]}-{f['next7d_90'][1]})"
        print(line)
    return sits


def cmd_backtest(train: tuple[str, str], test: tuple[str, str], tag: str) -> pd.DataFrame:
    OUT.mkdir(exist_ok=True)
    t0 = time.time()
    parts = []
    for a, b in (train, test):
        parts.append(usgs.catalog(utc(a) - timedelta(days=31), utc(b) + timedelta(days=9), 4.0))
    cat = pd.concat(parts).drop_duplicates("id").sort_values("time").reset_index(drop=True)
    print(f"catalog: {len(cat):,} M4+ quakes ({time.time() - t0:.0f} s)")
    seqs = {}
    for name, (a, b) in (("train", train), ("test", test)):
        ms = find_mainshocks(cat, utc(a), utc(b))
        seqs[name] = build_sequences(cat, ms)
        print(f"{name}: {len(seqs[name])} M6+ mainshocks {a} to {b}")
    f = fit(seqs["train"])
    f.save(OUT / ("params.json" if tag == "full" else f"params_{tag}.json"))
    print(f"fit on train: p={f.p:.2f} c={f.c:.3f} days, log10 K0 = {f.a:.2f} + {f.alpha:.2f}(M-4), prior shape {f.shape}")
    per, summ = score(seqs["test"], f)
    _, summ_train = score(seqs["train"], f)
    per.to_csv(OUT / f"per_mainshock_{tag}.csv", index=False)
    summ.to_csv(OUT / f"summary_{tag}.csv", index=False)
    bands = []
    for lo, hi in ((6.0, 6.5), (6.5, 7.0), (7.0, 10.0)):
        sub = seqs["test"][(seqs["test"]["mag"] >= lo) & (seqs["test"]["mag"] < hi)]
        if len(sub):
            _, s = score(sub, f)
            s.insert(0, "band", f"M{lo:g}-{hi:g}" if hi < 10 else f"M{lo:g}+")
            s.insert(1, "n", len(sub))
            bands.append(s)
    fmt = lambda d: md_table(d.drop(columns=["key"]))
    md = [f"# Backtest ({tag})", "",
          f"Run {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC on {platform.processor() or platform.machine()}, "
          f"Python {platform.python_version()}, {time.time() - t0:.0f} s.", "",
          f"Train {train[0]} to {train[1]}: {len(seqs['train'])} mainshocks. "
          f"Test {test[0]} to {test[1]}: {len(seqs['test'])} mainshocks.", "",
          f"Fitted on train only: p = {f.p:.2f}, c = {f.c:.3f} d, log10 K0 = {f.a:.2f} + {f.alpha:.2f}(M - 4), "
          f"prior shape = {f.shape}.", "",
          "## Test years (held out)", "", fmt(summ), "",
          "## Test years by mainshock size", "", md_table(pd.concat(bands).drop(columns=["key"])) if bands else "", "",
          "## Train years (in-sample, for reference)", "", fmt(summ_train), ""]
    (OUT / f"backtest_{tag}.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md[8:]))
    return summ


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", choices=["track", "backtest"])
    ap.add_argument("--smoke", action="store_true", help="tiny backtest + one replayed map")
    ap.add_argument("--as-of", help="UTC time to replay, e.g. 2023-02-08T12:00 (default: now)")
    ap.add_argument("--days", type=float, default=7.0)
    ap.add_argument("--min-mag", type=float, default=2.5)
    ap.add_argument("--out", type=Path, default=OUT / "report.html")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.smoke:
        summ = cmd_backtest(("2022-01-01", "2022-04-01"), ("2023-01-01", "2023-03-01"), "smoke")
        sits = cmd_track("2023-02-07T12:00", 2.0, 4.0, OUT / "report_smoke.html")
        ok = len(summ) == 3 and any(s["growing"] for s in sits)
        print("SMOKE OK" if ok else "SMOKE FAILED")
        return 0 if ok else 1
    if args.command == "backtest":
        cmd_backtest(("2020-01-01", "2023-01-01"), ("2023-01-01", "2025-01-01"), "full")
    elif args.command == "track":
        cmd_track(args.as_of, args.days, args.min_mag, args.out)
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
