"""Failure injection: the coordination faults this project exists to measure.

Each mode corrupts one specific stage of the sense -> communicate -> move loop,
so a result can be attributed to a stage rather than to "something went wrong".

    silent    an agent stops sensing, moving and broadcasting   (crash fault)
    byzantine an agent broadcasts an inflated reading           (value fault)
    stale     every message is delivered `delay` ticks late     (timing fault)
    lossy     every message is dropped with probability `p`     (omission fault)
    biased    an agent's own readings carry a constant offset   (sensor fault)

`none` is the control. Modes are independent, so several can run at once, but
the sweeps vary one at a time to keep attribution clean.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field as dc_field
from typing import Dict, List, Tuple

from swarm.agent import Agent, Message

MODES = ("none", "silent", "byzantine", "stale", "lossy", "biased")


@dataclass
class FailureModel:
    """Configuration for one experimental condition.

    ``n_faulty`` agents are chosen up front from a seeded RNG, so the same seed
    faults the same agents across communication modes and the comparison is paired.
    """

    mode: str = "none"
    n_faulty: int = 1
    onset_tick: int = 0
    inflation: float = 1.5
    bias: float = 30.0
    delay: int = 5
    loss_prob: float = 0.5
    seed: int | None = None

    faulty_ids: frozenset[int] = dc_field(default_factory=frozenset, init=False)
    _rng: random.Random = dc_field(default_factory=random.Random, init=False, repr=False)
    _queues: Dict[int, deque] = dc_field(default_factory=dict, init=False, repr=False)

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"Unknown failure mode {self.mode!r}; expected one of {MODES}.")
        self._rng = random.Random(self.seed)

    def assign(self, agents: List[Agent]) -> None:
        """Pick which agents are faulty. Call once, after the swarm is built."""
        if self.mode in ("none", "stale", "lossy") or not agents:
            self.faulty_ids = frozenset()
        else:
            n = min(self.n_faulty, len(agents))
            self.faulty_ids = frozenset(a.agent_id for a in self._rng.sample(agents, n))
        self._queues = {a.agent_id: deque() for a in agents}

    # -- per-stage hooks ------------------------------------------------
    def is_silent(self, agent: Agent, tick: int) -> bool:
        """True once a crash-faulted agent has stopped participating."""
        return self.mode == "silent" and agent.agent_id in self.faulty_ids and tick >= self.onset_tick

    def sensor_bias(self, agent: Agent, tick: int) -> float:
        """Additive offset on this agent's own readings."""
        if self.mode == "biased" and agent.agent_id in self.faulty_ids and tick >= self.onset_tick:
            return self.bias
        return 0.0

    def corrupt(self, agent: Agent, msg: Message, tick: int) -> Message:
        """Rewrite an outgoing claim. A byzantine agent overstates what it found."""
        if self.mode == "byzantine" and agent.agent_id in self.faulty_ids and tick >= self.onset_tick:
            # Inflate the liar's own best measurement, not its relayed belief: peers
            # echo the inflated claim back, and inflating the echo again compounds
            # the lie without bound (x1.5 per round, 4.8 became 9639 in 40 ticks).
            return Message(agent.agent_id, agent.personal_best_position,
                           agent.personal_best_reading * self.inflation, msg.tick)
        return msg

    def deliver(self, receiver_id: int, inbox: List[Message], tick: int) -> List[Message]:
        """Apply timing and omission faults to one agent's inbox."""
        if tick < self.onset_tick:
            return inbox
        if self.mode == "lossy":
            return [m for m in inbox if self._rng.random() >= self.loss_prob]
        if self.mode == "stale":
            q = self._queues.setdefault(receiver_id, deque())
            q.append(inbox)
            if len(q) <= self.delay:
                return []
            return q.popleft()
        return inbox

    def label(self) -> str:
        """Short identifier for CSV rows and plot legends."""
        if self.mode == "none":
            return "none"
        if self.mode == "stale":
            return f"stale(d={self.delay})"
        if self.mode == "lossy":
            return f"lossy(p={self.loss_prob})"
        if self.mode == "byzantine":
            return f"byzantine(n={self.n_faulty},x{self.inflation})"
        if self.mode == "biased":
            return f"biased(n={self.n_faulty},+{self.bias:g})"
        return f"{self.mode}(n={self.n_faulty})"
