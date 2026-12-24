"""Paired statistics quoted in the paper: success change and delay with 95% bootstrap intervals.

    python paper/stats.py paper/data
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
def boot(base, x):
    rng = random.Random(0); s = sorted(base)
    diff = [(x[k] is not None) - (base[k] is not None) for k in s]
    b = sorted(100 * sum(rng.choices(diff, k=len(diff))) / len(diff) for _ in range(4000))
    return f"{100*sum(diff)/len(diff):+.0f}pp [{b[100]:+.0f},{b[3899]:+.0f}]"
def delay(base, x):
    both = [x[k] - base[k] for k in base if base[k] is not None and x[k] is not None]
    if not both: return "-"
    rng = random.Random(0); b = sorted(st.median(rng.choices(both, k=len(both))) for _ in range(4000))
    return f"{st.median(both):+g} [{b[100]:+g},{b[3899]:+g}] n={len(both)}"
for rule in ("trust", "verify"):
    m = load(f"main/{rule}")
    for comm in ("none", "A", "B", "C"):
        for f in ("none", "silent", "biased", "byzantine", "stale", "lossy"):
            v = m[f, comm]; print(rule, comm, f"{f:10}", f"{sum(t is not None for t in v.values()):3}%", f"{med(v.values()):>6}", "" if f == "none" else boot(m["none", comm], v) + "  paired delay " + delay(m["none", comm], v))
    for n in (1, 2):
        l = load(f"liars_{n}/{rule}")
        for comm in "ABC":
            v = l["byzantine", comm]; print(rule, comm, f"{n} liar(s)", f"{sum(t is not None for t in v.values()):3}%", med(v.values()), boot(m["none", comm], v), " paired delay", delay(m["none", comm], v))
a = load("main/trust"); b = load("main/verify")
for c in "ABC": print("control trust vs verify", c, boot(a["none", c], b["none", c]))
