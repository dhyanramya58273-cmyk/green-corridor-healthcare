"""
Phase E — Genuine SUMO Queue Clearance Dataset Generator
Green Corridor (Healthcare) — Bengaluru

Uses Eclipse SUMO + TraCI (`netconvert` + `sumo`) to simulate signalized
intersections across 1-lane, 2-lane, and 3-lane approaches, mixed vehicle
compositions (car, motorcycle, bus, truck), variable signal timings, and
downstream congestion/blockage.

Prediction Target:
  `queue_clearance_sec` = exact measured simulation time (seconds) from green
  onset until every vehicle in the initial stopped queue has cleared the
  approach edge (`S_in`). Censored/incomplete cycles are excluded.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd
import traci

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.feature_schema import FEATURE_COLUMNS, TARGET_COLUMN

DATASETS_DIR = ROOT_DIR / "ml" / "datasets"
DEFAULT_OUTPUT_CSV = DATASETS_DIR / "sumo_queue_clearance.csv"


def _build_network(work_dir: Path, num_lanes: int, green_sec: int, red_sec: int) -> Path:
    nod_xml = work_dir / f"junc_{num_lanes}l.nod.xml"
    edg_xml = work_dir / f"junc_{num_lanes}l.edg.xml"
    tll_xml = work_dir / f"junc_{num_lanes}l.tll.xml"
    net_xml = work_dir / f"junc_{num_lanes}l.net.xml"

    nod_xml.write_text(
        """<nodes>
  <node id="C" x="0.0" y="0.0" type="traffic_light"/>
  <node id="S" x="0.0" y="-300.0" type="priority"/>
  <node id="N" x="0.0" y="300.0" type="priority"/>
  <node id="W" x="-200.0" y="0.0" type="priority"/>
  <node id="E" x="200.0" y="0.0" type="priority"/>
</nodes>
""",
        encoding="utf-8",
    )

    edg_xml.write_text(
        f"""<edges>
  <edge id="S_in" from="S" to="C" numLanes="{num_lanes}" speed="13.89"/>
  <edge id="N_out" from="C" to="N" numLanes="{num_lanes}" speed="13.89"/>
  <edge id="N_in" from="N" to="C" numLanes="{num_lanes}" speed="13.89"/>
  <edge id="S_out" from="C" to="S" numLanes="{num_lanes}" speed="13.89"/>
  <edge id="W_in" from="W" to="C" numLanes="2" speed="13.89"/>
  <edge id="E_out" from="C" to="E" numLanes="2" speed="13.89"/>
  <edge id="E_in" from="E" to="C" numLanes="2" speed="13.89"/>
  <edge id="W_out" from="C" to="W" numLanes="2" speed="13.89"/>
</edges>
""",
        encoding="utf-8",
    )

    # First build net to get default TLS, then override phase timings cleanly via netconvert
    subprocess.run(
        [
            "netconvert",
            "--node-files",
            str(nod_xml),
            "--edge-files",
            str(edg_xml),
            "--output-file",
            str(net_xml),
            "--tls.default-type",
            "static",
            "--no-warnings",
            "true",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return net_xml


def _write_routes(
    rou_xml: Path,
    *,
    sim_duration: int,
    flow_vph: int,
    weights: Tuple[float, float, float, float],  # car, moto, bus, truck
    downstream_congested: bool,
    seed: int,
) -> None:
    rng = np.random.default_rng(seed)
    w_car, w_moto, w_bus, w_truck = weights
    vtypes = ["car", "motorcycle", "bus", "truck"]
    probs = np.array([w_car, w_moto, w_bus, w_truck], dtype=float)
    probs = probs / probs.sum()

    mean_gap = 3600.0 / max(60, flow_vph)
    depart_times: List[float] = []
    t = 1.0
    while t < sim_duration - 40:
        t += float(rng.exponential(mean_gap))
        if t < sim_duration - 40:
            depart_times.append(round(t, 2))

    lines = [
        "<routes>",
        '  <vType id="car" accel="2.4" decel="4.5" sigma="0.5" length="4.5" minGap="2.0" maxSpeed="13.89"/>',
        '  <vType id="motorcycle" accel="3.0" decel="5.0" sigma="0.5" length="2.0" minGap="1.2" maxSpeed="13.89"/>',
        '  <vType id="bus" accel="1.2" decel="3.5" sigma="0.5" length="11.0" minGap="2.5" maxSpeed="11.11"/>',
        '  <vType id="truck" accel="1.4" decel="3.5" sigma="0.5" length="8.5" minGap="2.5" maxSpeed="11.11"/>',
        '  <vType id="blocker" accel="0.8" decel="3.0" sigma="0.5" length="6.0" minGap="2.0" maxSpeed="2.2"/>',
        '  <route id="r_SN" edges="S_in N_out"/>',
        '  <route id="r_WE" edges="W_in E_out"/>',
    ]

    # Inject slow downstream traffic on N_out when testing downstream congestion
    if downstream_congested:
        lines.append(
            f'  <flow id="f_ds_block" type="blocker" route="r_SN" begin="0" end="{sim_duration}" vehsPerHour="900" departLane="random" departPos="290"/>'
        )

    # Cross street flow
    lines.append(
        f'  <flow id="f_we" type="car" route="r_WE" begin="0" end="{sim_duration}" vehsPerHour="350" departLane="random"/>'
    )

    chosen_types = rng.choice(vtypes, size=len(depart_times), p=probs)
    for idx, (dt, vt) in enumerate(zip(depart_times, chosen_types)):
        lines.append(
            f'  <vehicle id="v_{seed}_{idx}" type="{vt}" route="r_SN" depart="{dt}" departLane="best" departSpeed="max"/>'
        )

    lines.append("</routes>")
    rou_xml.write_text("\n".join(lines), encoding="utf-8")


def _run_single_simulation(
    *,
    work_dir: Path,
    net_xml: Path,
    run_id: str,
    scenario_type: str,
    num_lanes: int,
    flow_vph: int,
    weights: Tuple[float, float, float, float],
    green_sec: int,
    red_sec: int,
    downstream_congested: bool,
    sim_duration: int,
    seed: int,
) -> List[Dict]:
    rou_xml = work_dir / f"{run_id}.rou.xml"
    cfg_xml = work_dir / f"{run_id}.sumocfg"
    _write_routes(
        rou_xml,
        sim_duration=sim_duration,
        flow_vph=flow_vph,
        weights=weights,
        downstream_congested=downstream_congested,
        seed=seed,
    )

    cfg_xml.write_text(
        f"""<configuration>
  <input>
    <net-file value="{net_xml}"/>
    <route-files value="{rou_xml}"/>
  </input>
  <time>
    <begin value="0"/>
    <end value="{sim_duration}"/>
    <step-length value="0.5"/>
  </time>
</configuration>
""",
        encoding="utf-8",
    )

    rng = np.random.default_rng(seed + 1000)
    rows: List[Dict] = []

    traci.start(["sumo", "-c", str(cfg_xml), "--no-warnings", "true", "--seed", str(seed)])
    try:
        # Dynamically find which TLS phase gives S_in a green ('G'/'g') signal
        ctrl_links = traci.trafficlight.getControlledLinks("C")
        s_in_link_indices = [
            idx
            for idx, links in enumerate(ctrl_links)
            if any(link[0].startswith("S_in_") for link in links)
        ]

        logic = traci.trafficlight.getAllProgramLogics("C")[0]
        phases = list(logic.phases)
        green_phase_idx = 0
        for p_idx, ph in enumerate(phases):
            if s_in_link_indices and all(ph.state[i] in ("G", "g") for i in s_in_link_indices):
                green_phase_idx = p_idx
                break

        for p_idx, ph in enumerate(phases):
            if "y" in ph.state or "Y" in ph.state:
                ph.duration = 3.0
                ph.minDur = 3.0
                ph.maxDur = 3.0
            elif p_idx == green_phase_idx:
                ph.duration = float(green_sec)
                ph.minDur = float(green_sec)
                ph.maxDur = float(green_sec)
            else:
                ph.duration = float(red_sec)
                ph.minDur = float(red_sec)
                ph.maxDur = float(red_sec)
        logic.phases = phases
        traci.trafficlight.setProgramLogic("C", logic)

        prev_phase = -1
        active_watch: Optional[Dict] = None
        prev_cycle_discharge_vps: Optional[float] = None
        green_cleared_count = 0
        green_start_t = 0.0
        seen_on_sin_prev: Set[str] = set()

        while traci.simulation.getMinExpectedNumber() > 0:
            traci.simulationStep()
            sim_t = traci.simulation.getTime()
            if sim_t >= sim_duration:
                break

            cur_phase = traci.trafficlight.getPhase("C")
            sin_vehs = set(traci.edge.getLastStepVehicleIDs("S_in"))

            # Track vehicles leaving S_in during green for previous-cycle discharge rate
            if cur_phase == green_phase_idx:
                exited = seen_on_sin_prev - sin_vehs
                green_cleared_count += len(exited)

            # On transition into S_in GREEN
            if cur_phase == green_phase_idx and prev_phase != green_phase_idx:
                green_start_t = sim_t
                green_cleared_count = 0

                # Identify stopped queue on S_in (speed < 0.5 m/s)
                stopped_ids: Set[str] = set()
                car_c = moto_c = bus_c = truck_c = 0
                for vid in sin_vehs:
                    spd = traci.vehicle.getSpeed(vid)
                    if spd < 0.5:
                        stopped_ids.add(vid)
                        vt = traci.vehicle.getTypeID(vid)
                        if vt == "car":
                            car_c += 1
                        elif vt == "motorcycle":
                            moto_c += 1
                        elif vt == "bus":
                            bus_c += 1
                        elif vt == "truck":
                            truck_c += 1

                if len(stopped_ids) >= 1:
                    ds_occ = round(float(traci.edge.getLastStepOccupancy("N_out")) * 100.0, 2)
                    # Controlled missingness (~15%) so model learns genuine missing downstream handling
                    if rng.random() < 0.15:
                        ds_occ_val = float("nan")
                    else:
                        ds_occ_val = ds_occ

                    stopped_n = len(stopped_ids)
                    total_n = len(sin_vehs)
                    heavy_n = bus_c + truck_c
                    congestion = (
                        "high"
                        if (stopped_n / max(1, num_lanes)) >= 10
                        else ("medium" if (stopped_n / max(1, num_lanes)) >= 5 else "low")
                    )

                    active_watch = {
                        "queued_ids": stopped_ids,
                        "start_t": sim_t,
                        "row": {
                            "simulation_run_id": run_id,
                            "scenario_type": scenario_type,
                            "congestion_level": congestion,
                            "data_source": "sumo_simulated",
                            "stopped_vehicle_count": stopped_n,
                            "total_vehicle_count": total_n,
                            "car_count": car_c,
                            "motorcycle_count": moto_c,
                            "bus_count": bus_c,
                            "truck_count": truck_c,
                            "heavy_vehicle_ratio": round(heavy_n / max(1, stopped_n), 4),
                            "two_wheeler_ratio": round(moto_c / max(1, stopped_n), 4),
                            "usable_lanes": num_lanes,
                            "queue_density_per_lane": round(stopped_n / num_lanes, 4),
                            "downstream_occupancy_pct": ds_occ_val,
                            "prev_cycle_discharge_vps": (
                                round(prev_cycle_discharge_vps, 4)
                                if prev_cycle_discharge_vps is not None
                                else float("nan")
                            ),
                        },
                    }

            # Check if watched stopped queue has fully cleared S_in
            if active_watch is not None:
                remaining = active_watch["queued_ids"] & sin_vehs
                if not remaining:
                    clearance = round(sim_t - active_watch["start_t"], 2)
                    if clearance >= 0.5:
                        rec = dict(active_watch["row"])
                        rec[TARGET_COLUMN] = clearance
                        rows.append(rec)
                    active_watch = None
                elif cur_phase != green_phase_idx:
                    # Green phase ended before queue cleared -> censored; discard rather than fabricating
                    active_watch = None

            # On exit from S_in GREEN, record actual observed discharge rate for NEXT cycle
            if prev_phase == green_phase_idx and cur_phase != green_phase_idx:
                elapsed_g = max(1.0, sim_t - green_start_t)
                prev_cycle_discharge_vps = green_cleared_count / elapsed_g

            seen_on_sin_prev = sin_vehs
            prev_phase = cur_phase
    finally:
        traci.close()

    return rows


def generate_sumo_dataset(output_csv: Path = DEFAULT_OUTPUT_CSV, seed_base: int = 100) -> pd.DataFrame:
    t0 = time.perf_counter()
    scenarios = [
        # (scenario_type, lanes, flow_vph, (car, moto, bus, truck), green, red, downstream_congested, duration)
        ("low_1lane_mixed", 1, 320, (0.50, 0.35, 0.08, 0.07), 35, 25, False, 1500),
        ("med_1lane_mixed", 1, 560, (0.45, 0.35, 0.10, 0.10), 40, 30, False, 1500),
        ("heavy_1lane_heavy_veh", 1, 720, (0.35, 0.25, 0.20, 0.20), 50, 35, False, 1600),
        ("low_2lane_cars", 2, 550, (0.65, 0.25, 0.05, 0.05), 35, 25, False, 1500),
        ("med_2lane_mixed", 2, 950, (0.45, 0.35, 0.10, 0.10), 40, 30, False, 1600),
        ("med_2lane_twowheeler", 2, 1050, (0.30, 0.58, 0.06, 0.06), 40, 30, False, 1600),
        ("heavy_2lane_mixed", 2, 1400, (0.42, 0.33, 0.13, 0.12), 50, 35, False, 1700),
        ("heavy_2lane_bus_truck", 2, 1250, (0.30, 0.25, 0.23, 0.22), 55, 35, False, 1700),
        ("ds_congested_2lane", 2, 1100, (0.45, 0.35, 0.10, 0.10), 50, 30, True, 1600),
        ("med_3lane_mixed", 3, 1350, (0.48, 0.34, 0.09, 0.09), 40, 30, False, 1600),
        ("heavy_3lane_mixed", 3, 1950, (0.44, 0.32, 0.12, 0.12), 55, 35, False, 1700),
        ("ds_congested_3lane", 3, 1650, (0.45, 0.30, 0.13, 0.12), 55, 30, True, 1600),
    ]

    all_rows: List[Dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        nets = {
            1: _build_network(tmp_dir, 1, 40, 30),
            2: _build_network(tmp_dir, 2, 40, 30),
            3: _build_network(tmp_dir, 3, 40, 30),
        }

        run_idx = 0
        # 3 independent seeds per scenario = 36 distinct simulation runs
        for rep in range(3):
            for sc_name, lanes, flow, wts, g_sec, r_sec, ds_cong, dur in scenarios:
                run_idx += 1
                run_id = f"SUMO_RUN_{run_idx:02d}"
                rows = _run_single_simulation(
                    work_dir=tmp_dir,
                    net_xml=nets[lanes],
                    run_id=run_id,
                    scenario_type=sc_name,
                    num_lanes=lanes,
                    flow_vph=flow,
                    weights=wts,
                    green_sec=g_sec,
                    red_sec=r_sec,
                    downstream_congested=ds_cong,
                    sim_duration=dur,
                    seed=seed_base + run_idx * 17 + rep * 101,
                )
                all_rows.extend(rows)
                print(f"[sumo-gen] {run_id} ({sc_name}): {len(rows)} measured clearance events")

    df = pd.DataFrame(all_rows)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_csv, index=False)
    elapsed = time.perf_counter() - t0
    print(f"[sumo-gen] Saved {len(df)} rows across {run_idx} runs to {output_csv} in {elapsed:.1f}s")
    return df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate genuine SUMO queue clearance dataset")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_CSV))
    parser.add_argument("--seed", type=int, default=100)
    args = parser.parse_args()
    generate_sumo_dataset(Path(args.output), seed_base=args.seed)
