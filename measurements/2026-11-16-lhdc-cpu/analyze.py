#!/usr/bin/env python3
"""Recalculate process CPU from stable Linux proc counters.

Input: process_cpu.tsv, emitted by sample.sh. Columns:
  unix_seconds  phase  process  pid  utime+stime_ticks  aggregate_busy  aggregate_idle

CLK_TCK is 100 on the measured device. A process stat sample contains the
whole process, including all its threads. Intervals that cross a PID change or
contain a counter reset are excluded. There is no AAC run in this directory.
"""
from collections import defaultdict
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLK_TCK = 100
CORES = 8
PROCS = ("audioserver", "audiohalservice.qti", "com.android.bluetooth")


def samples():
    result = []
    for line in (HERE / "process_cpu.tsv").read_text().splitlines():
        f = line.split("\t")
        if len(f) != 7:
            continue
        t, phase, proc, pid, ticks, busy, idle = f
        result.append({
            "t": int(t), "phase": phase, "proc": proc, "pid": pid,
            "ticks": int(ticks), "busy": int(busy), "idle": int(idle),
        })
    return result


def summarize():
    rows = samples()
    by_time = defaultdict(dict)
    for row in rows:
        by_time[row["t"]][row["proc"]] = row
    times = sorted(by_time)
    groups = {}
    for phase in ("idle", "playback"):
        per_process = defaultdict(list)
        combined = []
        soc_busy = []
        for before, after in zip(times, times[1:]):
            dt = after - before
            if dt < 1 or dt > 2:
                continue
            if any(by_time[before][p]["phase"] != phase or
                   by_time[after][p]["phase"] != phase for p in PROCS):
                continue
            total = 0.0
            parts = {}
            for proc in PROCS:
                a, b = by_time[before][proc], by_time[after][proc]
                if a["pid"] != b["pid"] or b["ticks"] < a["ticks"]:
                    break
                part = (b["ticks"] - a["ticks"]) / dt
                parts[proc] = part
                per_process[proc].append(part)
                total += part
            else:
                combined.append(total)
                a, b = by_time[before]["audioserver"], by_time[after]["audioserver"]
                db, di = b["busy"] - a["busy"], b["idle"] - a["idle"]
                if db + di > 0:
                    soc_busy.append(100 * db / (db + di))

        def stats(values):
            return {
                "samples": len(values),
                "mean_single_core_percent": round(statistics.mean(values), 2),
                "median_single_core_percent": round(statistics.median(values), 2),
                "min_single_core_percent": round(min(values), 2),
                "max_single_core_percent": round(max(values), 2),
            }

        groups[phase] = {
            "interval_count": len(combined),
            **stats(combined),
            "combined_mean_core_equivalents": round(statistics.mean(combined) / CLK_TCK, 4),
            "combined_mean_of_8_core_percent": round(statistics.mean(combined) / CLK_TCK / CORES * 100, 2),
            "processes_mean_single_core_percent": {
                proc: round(statistics.mean(values), 2) for proc, values in per_process.items()
            },
            "whole_soc_busy_mean_percent": round(statistics.mean(soc_busy), 2) if soc_busy else None,
        }
    result = {
        "clock_ticks_per_second": CLK_TCK,
        "cpu_cores": CORES,
        "measurement": "Linux proc stat, whole process including threads",
        "start_unix": times[0],
        "end_unix": times[-1],
        "duration_seconds": times[-1] - times[0],
        "groups": groups,
        "extra_during_playback_single_core_percent": round(
            groups["playback"]["mean_single_core_percent"] -
            groups["idle"]["mean_single_core_percent"], 2),
        "extra_during_playback_core_equivalents": round(
            (groups["playback"]["mean_single_core_percent"] -
             groups["idle"]["mean_single_core_percent"]) / 100, 4),
        "extra_during_playback_of_8_core_percent": round(
            (groups["playback"]["mean_single_core_percent"] -
             groups["idle"]["mean_single_core_percent"]) / 100 / CORES * 100, 2),
        "limits": [
            "one process-level LHDC V5 run, not a listening or power test",
            "not an AAC A/B test; no background-load isolation",
            "PID restarts and counter resets are excluded, not imputed",
            "percentages count CPU time, not energy or wattage",
        ],
    }
    return result


if __name__ == "__main__":
    print(json.dumps(summarize(), ensure_ascii=False, indent=2))
