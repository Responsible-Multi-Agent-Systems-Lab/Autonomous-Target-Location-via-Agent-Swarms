<h1 align="center">What Breaks a Swarm?</h1>

<p align="center">
  <strong>A live demo and testbed for failures in multi-agent search.</strong><br>
  <sub>Failures in Search and Rescue · AAMAS 2027 Demonstration Track · BITS Pilani, Hyderabad Campus</sub>
</p>

<p align="center">
  <img src="docs/demo.gif" alt="Two swarms search the same map. The healthy one gathers at the gas leak. The one with three liars gathers at a false leak, then finds the real one once its robots check claims for themselves." width="820">
</p>

<p align="center">
  <sub>Twelve robots look for a gas leak. On the right, three of them lie about where it is, and the
  others (orange) believe them.<br>Then the same map runs again with robots that double-check.
  Every frame is drawn from the real simulation.</sub>
</p>

<p align="center">
  <a href="#install-and-run">Install</a> ·
  <a href="#using-the-demo">Using the demo</a> ·
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#reproduce-the-results">Reproduce</a> ·
  <a href="#repository-layout">Layout</a>
</p>

<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/license-MIT-green"></a>
  <img alt="119 tests" src="https://img.shields.io/badge/tests-119-brightgreen">
  <img alt="Works offline" src="https://img.shields.io/badge/network-not%20needed-lightgrey">
</p>

---

**[Try the demo online](https://responsible-multi-agent-systems-lab.github.io/Autonomous-Target-Location-via-Agent-Swarms/)**, with nothing to install. The Python simulator runs inside your browser.

Robot teams find hazards faster when they share what they sense. The same messages can carry
one robot's mistake, or its lie, to every other robot. This testbed shows which failures a team
survives and which ones stop it.

- **See it.** A healthy swarm and a faulty one search the same map, side by side, in your browser.
- **Change it.** Choose what goes wrong, how many robots fail, who hears whom, and where the leak is.
- **Measure it.** The same simulator runs without a display over 100 maps, so no claim rests on one lucky run.

**The main finding:** when every robot hears every other, broken robots only slow the swarm down.
A single liar in thirty cuts success from 100% to 12% of maps, far below the 41% of robots that never talk.

It is meant for researchers, teachers and students who want to build resilient systems, which can
absorb different types of failures.

## Install and run

You need Python 3.11 or newer and a web browser. After the install, no network is needed.

```bash
git clone https://github.com/Responsible-Multi-Agent-Systems-Lab/Autonomous-Target-Location-via-Agent-Swarms.git
cd Autonomous-Target-Location-via-Agent-Swarms
```

**With [uv](https://docs.astral.sh/uv/)**, one command installs and starts the demo:

```bash
uv run start.py
```

**With pip, on Windows:**

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .
python start.py
```

**With pip, on Linux or macOS:**

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
python3 start.py
```

The demo opens at <http://127.0.0.1:8765/>. Press **Ctrl+C** in the terminal to stop it.

| Option | Effect |
|---|---|
| `--seed 7` | start on another map (default 3, the map in the animation) |
| `--port 8800` | use another port, for example when 8765 is taken |
| `--no-browser` | do not open a browser window |

## Using the demo

![The demo page: control panel on the left, the healthy swarm and the swarm with three liars side by side](docs/live_view.png)

Press **Start**, or click a map to place the leak there. Then try these:

1. **Do liars matter?** Keep *Liars* and press **Start**. The swarm on the right collects at the false leak.
2. **Do broken robots matter?** Under *What goes wrong*, choose *Crash* or *Lost messages*. The swarm still gathers.
3. **How few liars does it take?** Go back to *Liars* and drag the slider down to 1.
4. **Can the swarm recover?** When the swarm is fooled, press **Let robots double-check**. It finds the real leak, but later.
5. **Who spreads the lie?** Under *Who hears a robot*, compare *Nearby only* with *Nearby, passed on*. Try several maps with **Random map**.

| Control | Choices |
|---|---|
| What goes wrong | liars, crash, bad sensors, lost messages, late messages |
| How many robots | 3 to 30 in total, and how many of them fail |
| Who hears a robot | everyone, nearby with claims passed on, nearby only, nobody |

Blue robots work normally, orange ones believe the lie, and red ones are broken or lying. Drag a
3D map to turn it. The **?** button explains every option. The page opens with 12 robots, 3 of them
failing, so each robot is easy to follow. The results below use 30 robots.

## Results

How often the swarm gathers at the leak within 600 ticks, in % of 100 maps. In brackets, the
median number of ticks; a dash means the median run never gathered.

| | Nobody hears (`none`) | Everyone hears (`A`) | Nearby only (`B`) | Nearby, passed on (`C`) |
|---|---|---|---|---|
| healthy | 41 (-) | **100** (66) | 80 (430.5) | 87 (192) |
| 8 crash | 6 (-) | **100** (84.5) | 32 (-) | 48 (-) |
| 8 bad sensors | 42 (-) | **100** (71) | 80 (416.5) | 87 (197.5) |
| messages 5 ticks late | 41 (-) | **100** (71) | 80 (428) | 90 (202.5) |
| half the messages lost | 41 (-) | **100** (66.5) | 78 (428.5) | 85 (306.5) |
| **1 liar** |  | **12** (-) | 49 (-) | 7 (-) |
| **8 liars** | 41 (-) | **11** (-) | 0 (-) | 2 (-) |
| 1 liar, robots check claims |  | **100** (192) | 81 (355) | 88 (271) |
| 8 liars, robots check claims | 41 (-) | **100** (204) | 67 (513.5) | 77 (353) |

<sub>40x40 grid, 30 robots, radio radius 8, maps 1 to 100. Gathered means 20 of the 30 robots are at the leak, in every row.
The runs are in `paper/data/robots_30/`; the same runs with 12 robots are in `paper/data/main/` and `paper/data/liars_*/`.
The paper calls the four columns None, Global, Local and Gossip, and gives mean ± standard deviation instead of the median.</sub>

- **Broken robots only slow a connected swarm down.** Eight crashes cost `A` a median of 13 ticks.
- **Crashes do hurt a poorly connected swarm.** `B`, `C` and `none` lose 35 to 48 points, because
  fewer robots are left to find the leak and to gather at it.
- **Passing claims on is what spreads the lie.** `B` and `C` differ only in that. With one liar, `B`
  gathers on 49% of maps and `C` on 7%.
- **Checking claims restores the swarm, at a cost.** With eight liars, `A` gathers on every map
  again, but takes 120 ticks longer on the typical map (95% interval 104 to 139).

<details>
<summary><b>What these results do not show</b></summary>

- That an unchecked lie attracts robots follows from the movement rule. What is measured is the
  size of the damage, how few liars it takes, and the price of recovering.
- The check works because the liars keep to one false place. A liar that keeps moving the lie is not tested.
- The results hold for one grid size and radio radius, and for swarms of 12 and 30 robots.
- A faulty swarm can still win on a single map, because search is partly luck. With liars, the route
  to the lie sometimes passes the real leak, so the swarm finds it early. Read the 100-map numbers, not one map.
- The bad sensors above read 30 too low. A sensor that reads 30 too *high* does no harm in `A`, but it
  cuts `B` from 80% to 65%. Those runs are in `paper/data/robots_30/sensor_high/`.

</details>

## How it works

There is no central controller, and no robot is ever told where the leak is. Each robot repeats
three steps, and each fault corrupts exactly one of them. A crash is the exception: it stops the robot.

```mermaid
flowchart LR
    S["<b>Sense</b><br/>noisy readings of its own<br/>cell and its neighbours"] --> T["<b>Communicate</b><br/>send and hear claims<br/>about the best cell"] --> M["<b>Move</b><br/>step to the best<br/>neighbouring cell"] --> S
    F1(["bad sensor"]) -.-> S
    F2(["liar · late · lost"]) -.-> T
```

The browser and the experiments use the same simulator, so what you see is what is measured.

```mermaid
flowchart LR
    SIM["<b>simulation.py</b><br/>grid, field, agents, faults"] --> WEB["<b>web.py</b><br/>streams every tick"] --> PAGE["<b>web.html</b><br/>only draws what arrives"]
    SIM --> SWEEP["<b>sweep.py</b><br/>100 maps per condition"] --> CSV["<b>paper/data/</b><br/>one row per run"]
```

**Fair comparison.** A seed fixes the walls, the leak, the start cells, which robots fail, and separate
random draws for each robot and tick. So a fault cannot change what another robot senses, and
conditions are always compared on the same map.

<details>
<summary><b>The world</b></summary>

`grid.py` holds walls and 4-connected free space, checked to be fully connected. `field.py` hides a
source far from the start and defines

```
value(cell) = t_max * exp(-distance(cell, source) / decay_rate) + noise
```

The distance is walked around walls, not measured in a straight line, so a cell just behind a wall
reads cold. Beyond a tenth of the grid's side from the source there is only noise, so far
from the source only communication helps.

</details>

<details>
<summary><b>The agent</b></summary>

An agent knows its own noisy readings, its history of those readings, and the messages it
receives. The true source position is used only by the metrics and the drawing. Each tick it scores every
free neighbour `n` and steps to the best:

```
score(n) =  w  * momentum(n)                  # continuing the previous direction
         +  c1 * pull_pb * toward_pb(n)       # distance saved toward its own best reading
         +  c2 * pull_bb * toward_bb(n)       # distance saved toward the best claim it believes
         +  g  * sensed(n)                    # its own noisy reading of n
```

While its readings stay below three noise standard deviations it explores, until it senses signal or
hears a claim strong enough to mean that a peer stands on the source. Measuring a cell corrects the
agent's own belief about it, downward included.

By default it still believes the next claim it hears about that cell, so a liar that repeats itself
wins. With `--verify-claims` it ignores claims about cells it has measured. That is a separate
condition, not part of the baseline, and it also changes paths in runs without a fault.

</details>

<details>
<summary><b>Who hears whom</b></summary>

| Mode | Who hears it | What is said |
|---|---|---|
| `none` | nobody | nothing |
| `A` | everyone | best claim known, including hearsay |
| `B` | robots within the radius and in line of sight | only own measurements |
| `C` | robots within the radius and in line of sight | best claim known, including hearsay |

</details>

<details>
<summary><b>The five faults</b></summary>

| Fault | Step | Effect |
|---|---|---|
| `silent` | all | faulty robots crash and stop |
| `biased` | sense | faulty robots read every cell 30 too low; the leak reads 100 |
| `byzantine` | communicate | faulty robots claim to stand on the source, all at the same false cell, at least half the map's longest walk from the real one |
| `stale` | communicate | every message arrives 5 ticks late |
| `lossy` | communicate | each message is lost with probability 0.5 |

Count, strength and start time can be set on the command line.

</details>

## Reproduce the results

The raw rows behind the table are in [`paper/data/`](paper/data/). To compute the paired changes
and their 95% intervals from them:

```bash
python paper/stats.py paper/data             # takes a few minutes
```

To run every experiment again (needs bash, and the pip install above):

```bash
bash paper/run_experiments.sh 100 4 out      # maps, worker processes, output folder
```

This writes to `out/`, so the published rows stay as they are. On GitHub, pushing a tag named
`exp-<name>` runs the same script in [Actions](.github/workflows/experiments.yml).

To measure a setting of your own, with `.venv/bin/python` instead on Linux and macOS:

```bash
.venv/Scripts/python -m swarm.sweep --comm A B --failure byzantine --n-faulty 2 --seeds 20 --jobs 4 --out out/mine
.venv/Scripts/python -m swarm.sweep --help
```

To run the tests, which take about three minutes:

```bash
uv run --extra dev pytest -q
# or, with pip:  .venv/Scripts/pip install -e ".[dev]"  then  .venv/Scripts/python -m pytest -q
```

## Repository layout

```
start.py          starts the demo
api/index.py      the same demo, hosted on Vercel
pages/            the same demo as a static site, hosted on GitHub Pages
swarm/
  grid.py         walls, connectivity, walking distance, line of sight
  field.py        the hidden source and the readings around it
  agent.py        sensing, beliefs, messages, the movement rule
  failures.py     the five faults
  simulation.py   one tick, the four ways to communicate, the metrics
  web.py          demo server: runs the simulation and streams each tick
  web.html        demo page
  sweep.py        experiment runner, writes CSV
  visualize.py    older matplotlib viewer
tests/            pytest suite
paper/            experiment script, statistics and data
docs/             animation, screenshot, video script and background notes
```

## Authors

Aryaman Srivastava, Triyansh Agrawal and Jayati Deshmukh,
[Responsible Multi-Agent Systems Lab](https://github.com/Responsible-Multi-Agent-Systems-Lab),
BITS Pilani, Hyderabad Campus.

## Licence

The code and data are released under the [MIT licence](LICENSE). The LaTeX class, bibliography style
and Creative Commons badge in `paper/` belong to their own authors and keep their own terms.
