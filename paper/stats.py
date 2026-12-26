"""Paired statistics quoted in the paper: success change and delay with 95% bootstrap intervals,
and ticks as mean ± standard deviation. In the first figure of a line a failed run counts as 600 ticks.

    python paper/stats.py paper/data              # 12 robots
    python paper/stats.py paper/data/robots_30
"""
import csv, math, random, statistics as st, sys, pathlib
root = pathlib.Path(sys.argv[1])
def load(p):
    d = {}
    for r in csv.DictReader(open(root / p / "runs.csv", newline="")):
        d.setdefault((r["failure_mode"], r["comm_mode"]), {})[int(r["seed"])] = int(r["convergence_tick"]) if r["convergence_tick"] else None
    return d
def med(v):
    m = st.median(math.inf if t is None else t for t in v); return "never" if math.isinf(m) else f"{m:g}"
def spread(v):
    return f"{st.mean(v):.0f}±{st.stdev(v):.0f}"
def capped(d):
    return spread([600 if t is None else t for t in d.values()])
def boot(base, x):
    rng = random.Random(0); s = sorted(base)
    diff = [(x[k] is not None) - (base[k] is not None) for k in s]
    b = sorted(100 * sum(rng.choices(diff, k=len(diff))) / len(diff) for _ in range(4000))
    return f"{100*sum(diff)/len(diff):+.0f}pp [{b[100]:+.0f},{b[3899]:+.0f}]"
def delay(base, x):
    both = [x[k] - base[k] for k in base if base[k] is not None and x[k] is not None]
    if not both: return "-"
    rng = random.Random(0); b = sorted(st.median(rng.choices(both, k=len(both))) for _ in range(4000))
    return f"{st.median(both):+g} [{b[100]:+g},{b[3899]:+g}] {spread(both)} n={len(both)}"
for rule in ("trust", "verify"):
    m = load(f"main/{rule}")
    for comm in ("none", "A", "B", "C"):
        for f in ("none", "silent", "biased", "byzantine", "stale", "lossy"):
            v = m[f, comm]; print(rule, comm, f"{f:10}", f"{sum(t is not None for t in v.values()):3}%", f"{med(v.values()):>6}", capped(v), "" if f == "none" else boot(m["none", comm], v) + "  paired delay " + delay(m["none", comm], v))
    for n in sorted(int(p.name[6:]) for p in root.glob("liars_*")):
        l = load(f"liars_{n}/{rule}")
        for comm in "ABC":
            v = l["byzantine", comm]; print(rule, comm, f"{n} liar(s)", f"{sum(t is not None for t in v.values()):3}%", med(v.values()), capped(v), boot(m["none", comm], v), " paired delay", delay(m["none", comm], v))
a = load("main/trust"); b = load("main/verify")
for c in "ABC": print("control trust vs verify", c, boot(a["none", c], b["none", c]))
