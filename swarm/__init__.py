"""Coordination failure in multi-agent search.

A swarm of agents searches a walled 2D grid for a hidden source using only noisy
local sensing and peer-to-peer messages. Faults are injected into one stage of the
sense -> communicate -> move loop at a time, to measure which communication
topology survives which fault.

    python -m swarm.sweep --seeds 20 --jobs 8
    python -m swarm.visualize --comm C --failure byzantine --n-faulty 2
"""

from swarm.agent import Agent, Message
from swarm.failures import MODES as FAILURE_MODES, FailureModel
from swarm.field import ScalarField
from swarm.grid import Grid, generate_sparse_walls, line_of_sight
from swarm.simulation import COMM_MODES, Simulation, TickRecord

__all__ = [
    "Agent",
    "COMM_MODES",
    "FAILURE_MODES",
    "FailureModel",
    "Grid",
    "Message",
    "ScalarField",
    "Simulation",
    "TickRecord",
    "generate_sparse_walls",
    "line_of_sight",
]
