"""Tests for the swarm search simulation and its failure injection.

Run from the repository root: the modules import each other by bare name.

    .venv/Scripts/python -m pytest test_swarm.py -q
"""

from __future__ import annotations

import math
import random

import pytest

from swarm.agent import Agent, Message
from swarm.failures import FailureModel
from swarm.field import ScalarField, choose_distant_source, default_decay_rate
from swarm.grid import Grid, generate_sparse_walls, line_of_sight
from swarm.simulation import COMM_MODES, Simulation, station_start_positions


# -- grid ---------------------------------------------------------------
def test_generated_walls_leave_the_grid_connected():
    walls = generate_sparse_walls(20, 20, 0.2, seed=7)
    grid = Grid(20, 20, walls)  # raises if any free cell is cut off
    assert len(grid.free_cells) + len(grid.walls) == 400


def test_disconnected_grid_is_rejected():
    # A full column of walls splits a 5x5 grid in two.
    with pytest.raises(ValueError, match="not fully connected"):
        Grid(5, 5, {(2, y) for y in range(5)})


def test_distance_is_geodesic_not_euclidean():
    # A wall column with a gap at the bottom forces a detour.
    grid = Grid(5, 5, {(2, y) for y in range(1, 5)})
    assert grid.geodesic_distance((0, 4), (4, 4)) > 4
    assert grid.geodesic_distance((0, 4), (4, 4)) == 12


def test_unreachable_cells_are_infinitely_far():
    grid = Grid(3, 3)
    assert grid.geodesic_distance((0, 0), (5, 5)) == float("inf")


def test_bfs_cache_returns_consistent_results():
    grid = Grid(10, 10, generate_sparse_walls(10, 10, 0.1, seed=3))
    start = min(grid.free_cells)
    assert grid.bfs_distances(start) == dict(grid.bfs_distances(start))


def test_line_of_sight_blocked_by_a_wall():
    grid = Grid(5, 5, {(2, 2)})
    assert line_of_sight(grid, (0, 2), (4, 2)) is False
    assert line_of_sight(grid, (0, 0), (4, 0)) is True


# -- field --------------------------------------------------------------
def test_field_peaks_at_the_source_and_decays_with_distance():
    grid = Grid(15, 15)
    field = ScalarField(grid, seed=1, source=(7, 7), noise_std=0.0, gradient_fraction=1.0)
    assert field.value_at_deterministic((7, 7)) == pytest.approx(field.t_max)
    near = field.value_at_deterministic((7, 8))
    far = field.value_at_deterministic((7, 9))
    assert field.t_max > near > far > 0


def test_field_follows_the_geodesic_so_walls_bend_the_gradient():
    # (0,0) and (4,0) are equally far from the source in Euclidean terms, but a
    # wall makes one of them a long way around.
    grid = Grid(5, 5, {(1, y) for y in range(1, 5)})
    field = ScalarField(grid, seed=1, source=(0, 0), noise_std=0.0, decay_rate=3.0, gradient_fraction=1.0)
    assert grid.geodesic_distance((0, 0), (2, 4)) > math.dist((0, 0), (2, 4))
    assert field.value_at_deterministic((2, 4)) < field.value_at_deterministic((0, 4))


def test_walls_have_no_field_value():
    grid = Grid(5, 5, {(2, 2)})
    field = ScalarField(grid, seed=1, source=(0, 0))
    assert field.value_at((2, 2)) == float("-inf")


def test_same_seed_reproduces_the_same_source():
    grid = Grid(20, 20, generate_sparse_walls(20, 20, 0.15, seed=5))
    assert ScalarField(grid, seed=5).source == ScalarField(grid, seed=5).source


def test_distant_source_is_actually_distant():
    import random

    grid = Grid(30, 30)
    source = choose_distant_source(grid, [(0, 0)], random.Random(1), min_fraction=0.6)
    assert grid.geodesic_distance((0, 0), source) >= 0.6 * 58


def test_distant_source_is_far_from_every_origin():
    import random

    grid = Grid(30, 30)
    corners = [(0, 0), (29, 0), (0, 29), (29, 29)]
    source = choose_distant_source(grid, corners, random.Random(1), min_fraction=0.6)
    assert min(grid.geodesic_distance(c, source) for c in corners) >= 0.6 * 29


def test_decay_rate_scales_with_the_grid():
    assert default_decay_rate(Grid(60, 60)) > default_decay_rate(Grid(30, 30))


# -- agent --------------------------------------------------------------
def test_repeated_sensing_averages_towards_the_true_value():
    grid = Grid(11, 11)
    field = ScalarField(grid, seed=2, source=(5, 5), noise_std=5.0, decay_rate=4.0)
    agent = Agent(0, (5, 8), grid, seed=1)
    for _ in range(400):
        agent.sense(field)
    truth = field.value_at_deterministic((5, 8))
    assert abs(agent.last_reading - truth) < 1.0


def test_agent_revises_a_belief_downward_when_it_measures_the_cell_itself():
    grid = Grid(11, 11)
    field = ScalarField(grid, seed=2, source=(10, 10), noise_std=0.0, decay_rate=3.0, gradient_fraction=1.0)
    agent = Agent(0, (0, 0), grid, seed=1)
    agent.receive([Message(sender_id=9, position=(0, 0), reading=999.0, tick=1)])
    assert agent.believed_best_reading == 999.0
    agent.sense(field)
    assert agent.believed_best_reading < 999.0


def test_agent_adopts_a_stronger_claim_from_a_peer():
    grid = Grid(11, 11)
    agent = Agent(0, (0, 0), grid, seed=1)
    agent.receive([Message(sender_id=1, position=(9, 9), reading=80.0, tick=1)])
    assert agent.believed_best_position == (9, 9)
    agent.receive([Message(sender_id=2, position=(4, 4), reading=10.0, tick=2)])
    assert agent.believed_best_position == (9, 9)


def test_agent_only_ever_steps_onto_a_free_neighbour():
    grid = Grid(9, 9, generate_sparse_walls(9, 9, 0.2, seed=4))
    start = min(grid.free_cells)
    field = ScalarField(grid, seed=4, source=max(grid.free_cells))
    agent = Agent(0, start, grid, seed=1)
    for _ in range(150):
        previous = agent.position
        agent.sense(field)
        agent.decide_and_move(field)
        assert agent.position in grid.free_cells
        assert agent.position in grid.neighbours(*previous) or agent.position == previous


def test_relay_emits_hearsay_and_non_relay_emits_only_own_measurements():
    grid = Grid(9, 9)
    agent = Agent(0, (0, 0), grid, seed=1)
    agent.receive([Message(sender_id=1, position=(8, 8), reading=90.0, tick=1)])
    assert agent.emit(2, relay=True).position == (8, 8)
    assert agent.emit(2, relay=False).position == (0, 0)


# -- simulation ---------------------------------------------------------
def test_same_seed_reproduces_the_whole_run():
    a = Simulation(20, 20, num_agents=5, communication_mode="B", seed=11).run(max_ticks=60)
    b = Simulation(20, 20, num_agents=5, communication_mode="B", seed=11).run(max_ticks=60)
    assert a == b


def test_different_seeds_give_different_problems():
    a = Simulation(20, 20, num_agents=5, seed=11).run(max_ticks=30)
    b = Simulation(20, 20, num_agents=5, seed=12).run(max_ticks=30)
    assert a["source"] != b["source"]


@pytest.mark.parametrize("mode", COMM_MODES)
def test_every_comm_mode_runs_and_logs(mode):
    sim = Simulation(20, 20, num_agents=5, communication_mode=mode, seed=3)
    sim.run(max_ticks=40, stop_on_convergence=False)
    assert len(sim.log) == 40
    assert (sum(r.n_messages for r in sim.log) == 0) == (mode == "none")


def test_unknown_comm_mode_is_rejected():
    with pytest.raises(ValueError, match="Unknown communication mode"):
        Simulation(10, 10, communication_mode="Z", seed=1)


def test_the_source_never_starts_next_to_the_swarm():
    sim = Simulation(30, 30, num_agents=4, seed=6)
    assert len(sim.start_cells) == 4
    assert min(sim.field.distance_to_source(c) for c in sim.start_cells) > 10


def test_an_explicit_source_overrides_placement_and_must_be_free():
    sim = Simulation(30, 30, num_agents=4, seed=6)
    cell = sorted(sim.grid.free_cells)[0]
    assert Simulation(30, 30, num_agents=4, seed=6, source=cell).field.source == cell
    wall = next(iter(sim.grid.walls))
    with pytest.raises(ValueError, match="not a free cell"):
        Simulation(30, 30, num_agents=4, seed=6, source=wall)


def test_agents_start_on_distinct_cells_grouped_at_stations():
    sim = Simulation(30, 30, num_agents=12, seed=6)
    positions = [a.position for a in sim.agents]
    assert len(set(positions)) == len(positions)
    assert len(set(positions)) == 12
    assert set(positions) <= sim.grid.free_cells


def test_station_starts_depend_on_the_seed():
    def starts(seed):
        return Simulation(30, 30, num_agents=12, seed=seed).start_cells
    assert starts(6) == starts(6)
    assert starts(6) != starts(7)


def test_stations_spread_across_the_grid_not_the_edge():
    grid = Grid(40, 40)
    starts = station_start_positions(grid, 6, random.Random(1))
    assert len(set(starts)) == 6
    assert {c[0] * 3 // 40 for c in starts} == {0, 1, 2}
    assert {c[1] * 2 // 40 for c in starts} == {0, 1}
    assert any(min(c[0], c[1], 39 - c[0], 39 - c[1]) >= 5 for c in starts)


def test_explicit_start_cells_override_placement_and_must_be_free():
    sim = Simulation(30, 30, num_agents=3, seed=6)
    cells = sorted(sim.grid.free_cells)[:3]
    assert [a.position for a in Simulation(30, 30, num_agents=3, seed=6, start_cells=cells).agents] == cells
    with pytest.raises(ValueError, match="start cells"):
        Simulation(30, 30, num_agents=3, seed=6, start_cells=cells[:2])
    with pytest.raises(ValueError, match="start cells"):
        Simulation(30, 30, num_agents=3, seed=6, start_cells=[*cells[:2], next(iter(sim.grid.walls))])


def test_stations_fill_a_small_grid_without_stacking_agents():
    positions = station_start_positions(Grid(4, 4), 14, random.Random(1))
    assert len(set(positions)) == 14


def test_communication_beats_the_silent_baseline_over_several_seeds():
    """The headline claim: once one agent reaches the source, a blackboard brings the rest in."""
    def total_ticks(mode):
        total = 0
        for seed in range(1, 9):
            sim = Simulation(40, 40, num_agents=12, communication_mode=mode, seed=seed)
            sim.run(max_ticks=600, stop_on_convergence=True)
            total += sim.convergence_tick or 600
        return total

    assert total_ticks("A") < 0.5 * total_ticks("none")


def test_metrics_csv_has_a_row_per_tick(tmp_path):
    sim = Simulation(15, 15, num_agents=3, seed=2)
    sim.run(max_ticks=25, stop_on_convergence=False)
    out = tmp_path / "metrics.csv"
    sim.export_metrics_csv(str(out))
    lines = out.read_text().strip().splitlines()
    assert len(lines) == 26
    assert lines[0].startswith("tick,n_arrived")


# -- failure injection --------------------------------------------------
def test_unknown_failure_mode_is_rejected():
    with pytest.raises(ValueError, match="Unknown failure mode"):
        FailureModel(mode="meltdown")


def test_the_same_seed_faults_the_same_agents():
    agents = [Agent(i, (0, 0), Grid(5, 5), seed=i) for i in range(10)]
    a = FailureModel(mode="silent", n_faulty=3, seed=9)
    b = FailureModel(mode="silent", n_faulty=3, seed=9)
    a.assign(agents)
    b.assign(agents)
    assert a.faulty_ids == b.faulty_ids and len(a.faulty_ids) == 3


def test_a_silent_agent_stops_moving_at_onset():
    failure = FailureModel(mode="silent", n_faulty=2, onset_tick=5, seed=1)
    sim = Simulation(20, 20, num_agents=6, failure=failure, seed=1)
    for _ in range(4):
        sim.run_tick()
    assert all(a.active for a in sim.agents)
    sim.run_tick()
    frozen = [a for a in sim.agents if a.agent_id in failure.faulty_ids]
    assert len(frozen) == 2 and not any(a.active for a in frozen)

    positions = [a.position for a in frozen]
    for _ in range(20):
        sim.run_tick()
    assert [a.position for a in frozen] == positions


def liar_swarm(**kwargs):
    failure = FailureModel(mode="byzantine", n_faulty=3, seed=4)
    return Simulation(40, 40, num_agents=12, communication_mode="A", failure=failure, seed=4, **kwargs)


def test_a_liar_reports_the_source_value_at_a_cell_far_from_the_source():
    sim = liar_swarm()
    liar = next(a for a in sim.agents if a.agent_id in sim.failure.faulty_ids)
    said = sim.failure.corrupt(liar, liar.emit(1), tick=1)
    assert said.reading == sim.field.t_max
    assert said.position == sim.failure.decoy == liar_swarm().failure.decoy
    assert sim.field.distance_to_source(said.position) > 5 * sim.arrival_radius


def test_liars_stop_the_swarm_and_checking_claims_brings_it_back():
    trusting, checking = liar_swarm(), liar_swarm(verify_claims=True)
    trusting.run(600)
    checking.run(600)
    assert trusting.convergence_tick is None
    assert checking.convergence_tick is not None


def test_a_checked_claim_is_not_believed_again():
    for verify, believed in ((False, (1, 0)), (True, (0, 0))):
        agent = Agent(0, (0, 0), Grid(3, 1), verify_claims=verify, seed=1)
        agent._counts[(1, 0)] = 1
        agent.receive([Message(sender_id=1, position=(1, 0), reading=100.0, tick=1)])
        assert agent.believed_best_position == believed


def test_a_crash_does_not_change_what_healthy_agents_sense():
    def first_readings(mode):
        sim = Simulation(30, 30, num_agents=8, failure=FailureModel(mode=mode, n_faulty=3, seed=4), seed=4)
        sim.run_tick()
        return {a.agent_id: a.last_reading for a in sim.agents if a.active}

    healthy, crashed = first_readings("none"), first_readings("silent")
    assert len(crashed) == 5
    assert all(healthy[i] == reading for i, reading in crashed.items())


def test_an_agent_that_crashed_at_the_source_has_not_arrived():
    failure = FailureModel(mode="silent", n_faulty=1, seed=1)
    sim = Simulation(20, 20, wall_density=0.0, num_agents=2, failure=failure, seed=1,
                     source=(10, 10), start_cells=[(10, 10), (0, 0)])
    failure.faulty_ids = frozenset({0})
    record = sim.run_tick()
    assert (record.n_arrived, record.n_active) == (0, 1)
    assert sim.convergence_tick is None


def test_stale_delivery_holds_messages_back_by_the_delay():
    failure = FailureModel(mode="stale", delay=3, seed=1)
    failure.assign([Agent(i, (0, 0), Grid(5, 5), seed=i) for i in range(2)])
    sent = [Message(sender_id=1, position=(1, 1), reading=5.0, tick=t) for t in range(6)]
    delivered = [failure.deliver(0, [sent[t]], tick=t) for t in range(6)]
    assert delivered[:3] == [[], [], []]
    assert delivered[3] == [sent[0]]


def test_lossy_delivery_drops_roughly_the_configured_share():
    failure = FailureModel(mode="lossy", loss_prob=0.5, seed=1)
    failure.assign([Agent(0, (0, 0), Grid(5, 5), seed=0)])
    inbox = [Message(sender_id=i, position=(1, 1), reading=1.0, tick=0) for i in range(2000)]
    kept = len(failure.deliver(0, inbox, tick=0))
    assert 900 < kept < 1100


def test_a_biased_sensor_shifts_only_the_faulty_agent():
    failure = FailureModel(mode="biased", n_faulty=1, bias=50.0, seed=2)
    sim = Simulation(20, 20, num_agents=4, failure=failure, seed=2)
    faulty = next(a for a in sim.agents if a.agent_id in failure.faulty_ids)
    healthy = next(a for a in sim.agents if a.agent_id not in failure.faulty_ids)
    sim.run_tick()
    assert faulty.last_reading > healthy.last_reading + 40


def test_the_control_condition_injects_nothing():
    failure = FailureModel(mode="none", n_faulty=5, seed=1)
    sim = Simulation(20, 20, num_agents=5, failure=failure, seed=1)
    sim.run(max_ticks=30, stop_on_convergence=False)
    assert not failure.faulty_ids
    assert all(a.active for a in sim.agents)


def test_a_delay_destroys_retraction_for_relayed_beliefs_but_not_first_hand_ones():
    """Why stale messages break gossip but not local broadcast.

    A relayed belief keeps circulating after its author has measured the cell and
    lowered its estimate, so a correction has to outrun copies of the claim it is
    correcting. Delay the delivery by even one tick and the correction almost always
    loses: the swarm-wide claim rarely falls. Mode B is immune
    because a claim is only ever asserted by the agent that measured it, so a
    retraction has no stale copy to compete with.

    A relayed claim can only fall when every agent holding it re-measures in the
    same tick, which happens while agents move as a pack. Spread starts reach the
    source without ever forming a false peak to retract, so the swarm starts on
    one shared cell here, where the mechanism is exercised.
    """
    def retractions(comm, delay, seed):
        failure = FailureModel(mode="stale", delay=delay, seed=seed) if delay else None
        corner = Simulation(40, 40, num_agents=12, seed=seed).start_cells[0]
        sim = Simulation(
            40, 40, num_agents=12, communication_mode=comm, failure=failure, seed=seed,
            start_cells=[corner] * 12,
        )
        falls, previous = 0, float("-inf")
        for _ in range(300):
            sim.run_tick()
            peak = max(a.believed_best_reading for a in sim.agents)
            falls += peak < previous - 1e-9
            previous = peak
        return falls

    seeds = range(1, 7)
    total = lambda comm, delay: sum(retractions(comm, delay=delay, seed=s) for s in seeds)
    for relaying_mode in ("A", "C"):
        assert total(relaying_mode, 0) > 3 * total(relaying_mode, 1)
    assert total("B", 1) >= 0.5 * total("B", 0) > 0


def test_energy_counts_moves_and_every_transmission():
    sim = Simulation(grid_width=20, grid_height=20, num_agents=4, communication_mode="A",
                     move_cost=1.0, message_cost=0.5, seed=2)
    record = sim.run_tick()
    moved = sum(a.position != s for a, s in zip(sim.agents, sim.start_cells))
    assert record.energy_used == pytest.approx(moved * 1.0 + 4 * 3 * 0.5)


def test_without_communication_only_moves_cost_energy():
    sim = Simulation(grid_width=20, grid_height=20, num_agents=4, communication_mode="none",
                     move_cost=1.0, message_cost=5.0, seed=2)
    record = sim.run_tick()
    assert record.energy_used == sum(a.position != s for a, s in zip(sim.agents, sim.start_cells))


class _BlindField:
    """A field outside the gradient zone that fails loudly if an agent asks for the source distance."""

    t_max = 100.0

    def __init__(self, mode):
        self._search_mode = mode

    def distance_to_source(self, pos):
        raise AssertionError("agent read the source distance outside the gradient zone")


@pytest.mark.parametrize("mode", ["bfs", "dfs", "random", "least", "levy"])
def test_outside_the_gradient_zone_agents_never_read_the_source(mode):
    grid = Grid(10, 10)
    agent = Agent(0, (5, 5), grid, epsilon=0.0, seed=1)
    field = _BlindField(mode)
    for _ in range(50):
        agent.decide_and_move(field)
    assert len(agent.visited_cells) > 1


def test_dfs_backtracks_out_of_a_dead_end():
    grid = Grid(3, 1)
    agent = Agent(0, (0, 0), grid, epsilon=0.0, seed=1)
    field = _BlindField("dfs")
    path = []
    for _ in range(3):
        agent.decide_and_move(field)
        path.append(agent.position)
    assert path == [(1, 0), (2, 0), (1, 0)]


def test_bfs_heads_for_the_nearest_unexplored_frontier():
    grid = Grid(5, 1)
    agent = Agent(0, (0, 0), grid, epsilon=0.0, seed=1)
    agent.visited_cells = {(0, 0), (1, 0), (2, 0), (3, 0)}
    assert agent._bfs_step(grid.neighbours(0, 0)) == (1, 0)
    agent.position = (3, 0)
    assert agent._bfs_step(grid.neighbours(3, 0)) == (4, 0)


def test_least_visited_steps_onto_the_neighbour_stood_on_least():
    grid = Grid(3, 1)
    agent = Agent(0, (1, 0), grid, epsilon=0.0, seed=1)
    agent._visits = {(0, 0): 3, (1, 0): 1, (2, 0): 1}
    assert agent._least_step(grid.neighbours(1, 0)) == (2, 0)


def test_levy_walk_keeps_a_heading_for_a_run():
    grid = Grid(20, 20)
    agent = Agent(0, (10, 10), grid, epsilon=0.0, levy_alpha=1.5, seed=3)
    field = _BlindField("levy")
    headings = []
    for _ in range(30):
        before = agent.position
        agent.decide_and_move(field)
        headings.append((agent.position[0] - before[0], agent.position[1] - before[1]))
    assert any(a == b != (0, 0) for a, b in zip(headings, headings[1:]))


class _FlatField:
    _search_mode = "bfs"

    def value_at(self, pos, rng=None):
        return 0.0

    t_max = 100.0


def test_an_agent_on_flat_ground_walks_to_a_reported_peak():
    grid = Grid(20, 1)
    agent = Agent(0, (0, 0), grid, epsilon=0.0, seed=1)
    agent.sense(_FlatField())
    agent.believed_best_reading, agent.believed_best_position = 90.0, (15, 0)
    for _ in range(15):
        agent.decide_and_move(_FlatField())
    assert agent.position == (15, 0)


def test_an_agent_on_flat_ground_ignores_a_claim_below_source_level():
    grid = Grid(20, 1)
    agent = Agent(0, (10, 0), grid, epsilon=0.0, seed=1)
    agent.sense(_FlatField())
    agent.believed_best_reading, agent.believed_best_position = 7.0, (19, 0)
    for _ in range(30):
        agent.decide_and_move(_FlatField())
    assert len(agent.visited_cells) == 20


@pytest.mark.parametrize("search", ["bfs", "dfs", "least", "levy", "random"])
def test_no_search_mode_moves_an_agent_more_than_one_step(search):
    sim = Simulation(30, 30, num_agents=8, communication_mode="none", seed=1)
    sim.field._search_mode = search
    for _ in range(150):
        before = [a.position for a in sim.agents]
        sim.run_tick()
        for agent, old in zip(sim.agents, before):
            assert agent.position == old or agent.position in sim.grid.neighbours(*old)


def test_exploration_noise_can_be_switched_off():
    sim = Simulation(20, 20, num_agents=2, epsilon=0.0, seed=1)
    sim.run_tick()
    assert all(a.epsilon == 0.0 for a in sim.agents)


def test_recorded_links_are_the_pairs_in_range_before_the_move():
    sim = Simulation(20, 20, num_agents=8, communication_mode="B", seed=3)
    for _ in range(20):
        expected = {(a.agent_id, b.agent_id) for a in sim.agents for b in sim.agents
                    if a.agent_id < b.agent_id and sim._can_hear(a, b)}
        sim.run_tick()
        assert sim.last_links == expected


def gather_ticks(seeds, **failure):
    return [
        Simulation(40, 40, num_agents=12, communication_mode="A", seed=s,
                   failure=FailureModel(n_faulty=3, seed=s, **failure)).run(600)["convergence_tick"] or 601
        for s in seeds
    ]


@pytest.mark.parametrize("mode", ["silent", "biased", "stale", "lossy"])
def test_a_fault_does_not_speed_the_swarm_up(mode):
    seeds = range(1, 9)
    for healthy, faulty in zip(gather_ticks(seeds, mode="none"), gather_ticks(seeds, mode=mode)):
        assert faulty >= healthy - 2


def test_a_crashed_swarm_needs_as_many_arrivals_as_a_healthy_one():
    for mode in ("none", "silent"):
        sim = Simulation(40, 40, num_agents=12, communication_mode="A", seed=3,
                         failure=FailureModel(mode=mode, n_faulty=3, seed=3))
        sim.run(600)
        assert sim.log[-1].n_arrived >= 8
        assert all(r.n_arrived < 8 for r in sim.log[:-1])
