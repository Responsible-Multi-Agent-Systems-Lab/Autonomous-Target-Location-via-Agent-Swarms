import json
import sys
from concurrent.futures import ProcessPoolExecutor

from swarm.simulation import Simulation

MODES = ("none", "A", "B", "C")


def one(args):
    m, s = args
    sim = Simulation(40, 40, num_agents=12, communication_mode=m, seed=s)
    sim.run(max_ticks=600, stop_on_convergence=False)
    return m, s, [r.n_arrived for r in sim.log], [r.mean_distance for r in sim.log]


if __name__ == "__main__":
    jobs = [(m, s) for m in MODES for s in range(1, 51)]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, jobs))
    out = {}
    for m in MODES:
        rs = [r for r in res if r[0] == m]
        T = len(rs[0][2])
        out[m] = {
            "arrived": [round(sum(r[2][t] for r in rs) / len(rs), 2) for t in range(T)],
            "dist": [round(sum(r[3][t] for r in rs) / len(rs), 2) for t in range(T)],
        }
    json.dump(out, open(sys.argv[1], "w"))
    for m in out:
        a = out[m]["arrived"]
        print(m, "t50", a[49], "t100", a[99], "t200", a[199], "t600", a[-1])
