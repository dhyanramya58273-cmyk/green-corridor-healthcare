"""
Phase I.1 — Fair 5-Way Multi-Seed SUMO + TraCI Signal Simulation Benchmark
Green Corridor (Healthcare) — Bengaluru

Compares under identical traffic demand, ambulance routes, and random seeds:
  A. fixed_time       — Traditional fixed-time traffic signals
  B. reactive         — Reactive ambulance preemption (close-range <= 120m)
  C. predictive_math  — Predictive mathematical baseline + safe transitions
  D. predictive_lgbm  — Phase I LightGBM + fixed buffer + safe transitions
  E. adaptive_lgbm    — Phase I.1 Adaptive LightGBM (axis-aware lead time,
                        cross-traffic damping, bounded green, safe recovery)

Outputs:
  - ml/artifacts/phase_i_benchmark_results.csv
  - ml/artifacts/phase_i_benchmark_report.json
  - ml/artifacts/plots/phase_i_benchmark_comparison.png
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
import numpy as np
import pandas as pd
import traci

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.services.queue_clearance_service import queue_clearance_service  # noqa: E402
from backend.services.signal_simulation_service import (  # noqa: E402
    SignalStateMachine,
    compute_adaptive_lead_time_sec,
    compute_preparation_lead_time_sec,
)
from ml.generate_sumo_dataset import _build_network  # noqa: E402
from ml.train_and_evaluate import mathematical_baseline_predict  # noqa: E402

ARTIFACTS_DIR = ROOT_DIR / "ml" / "artifacts"
PLOTS_DIR = ARTIFACTS_DIR / "plots"

STRATEGIES = (
    "fixed_time",
    "reactive",
    "predictive_math",
    "predictive_lgbm",
    "adaptive_lgbm",
)


def _write_benchmark_routes(
    rou_xml: Path,
    *,
    sim_duration: int,
    flow_sn_vph: int,
    flow_we_vph: int,
    ambulances: List[Tuple[str, str, float]],
    downstream_mode: str,  # "none", "moderate", "blocked"
    seed: int,
) -> None:
    rng = np.random.default_rng(seed)
    vtypes = ["car", "motorcycle", "bus", "truck"]
    probs = np.array([0.48, 0.34, 0.09, 0.09])

    lines = [
        "<routes>",
        '  <vType id="car" accel="2.4" decel="4.5" sigma="0.5" length="4.5" minGap="2.0" maxSpeed="13.89"/>',
        '  <vType id="motorcycle" accel="3.0" decel="5.0" sigma="0.5" length="2.0" minGap="1.2" maxSpeed="13.89"/>',
        '  <vType id="bus" accel="1.2" decel="3.5" sigma="0.5" length="11.0" minGap="2.5" maxSpeed="11.11"/>',
        '  <vType id="truck" accel="1.4" decel="3.5" sigma="0.5" length="8.5" minGap="2.5" maxSpeed="11.11"/>',
        '  <vType id="ambulance" accel="2.8" decel="5.0" sigma="0.2" length="5.5" minGap="2.0" maxSpeed="15.0" color="220,38,38" vClass="emergency"/>',
        '  <vType id="slow_ds" accel="1.0" decel="3.0" sigma="0.5" length="5.5" minGap="2.0" maxSpeed="4.8"/>',
        '  <vType id="blocker" accel="0.8" decel="3.0" sigma="0.5" length="6.0" minGap="2.0" maxSpeed="2.0"/>',
        '  <route id="r_SN" edges="S_in N_out"/>',
        '  <route id="r_WE" edges="W_in E_out"/>',
    ]

    if downstream_mode == "moderate":
        lines.append(
            f'  <flow id="f_ds_mod" type="slow_ds" route="r_SN" begin="0" end="{sim_duration}" vehsPerHour="320" departLane="random" departPos="280"/>'
        )
    elif downstream_mode == "blocked":
        lines.append(
            f'  <flow id="f_ds_block" type="blocker" route="r_SN" begin="0" end="{sim_duration}" vehsPerHour="900" departLane="random" departPos="280"/>'
        )

    veh_entries: List[Tuple[float, str]] = []
    gap_sn = 3600.0 / max(60, flow_sn_vph)
    t = 1.0
    idx = 0
    while t < sim_duration - 60:
        t += float(rng.exponential(gap_sn))
        if t < sim_duration - 60:
            vt = rng.choice(vtypes, p=probs)
            veh_entries.append((
                t,
                f'  <vehicle id="sn_{idx}" type="{vt}" route="r_SN" depart="{t:.2f}" departLane="best" departSpeed="max"/>',
            ))
            idx += 1

    gap_we = 3600.0 / max(60, flow_we_vph)
    t = 2.0
    idx = 0
    while t < sim_duration - 60:
        t += float(rng.exponential(gap_we))
        if t < sim_duration - 60:
            vt = rng.choice(vtypes, p=probs)
            veh_entries.append((
                t,
                f'  <vehicle id="we_{idx}" type="{vt}" route="r_WE" depart="{t:.2f}" departLane="best" departSpeed="max"/>',
            ))
            idx += 1

    for amb_id, route_id, dep_t in ambulances:
        veh_entries.append((
            dep_t,
            f'  <vehicle id="{amb_id}" type="ambulance" route="{route_id}" depart="{dep_t:.2f}" departLane="best" departSpeed="max"/>',
        ))

    veh_entries.sort(key=lambda x: x[0])
    for _, xml_line in veh_entries:
        lines.append(xml_line)

    lines.append("</routes>")
    rou_xml.write_text("\n".join(lines), encoding="utf-8")


def _count_stopped_classes(edge_id: str) -> Tuple[int, int, Dict[str, int]]:
    vehs = traci.edge.getLastStepVehicleIDs(edge_id)
    cls_counts = {"Cars": 0, "Two-wheelers": 0, "Buses": 0, "Trucks": 0}
    stopped = 0
    for vid in vehs:
        if traci.vehicle.getSpeed(vid) < 0.5:
            stopped += 1
            vt = traci.vehicle.getTypeID(vid)
            if vt == "car":
                cls_counts["Cars"] += 1
            elif vt == "motorcycle":
                cls_counts["Two-wheelers"] += 1
            elif vt == "bus":
                cls_counts["Buses"] += 1
            elif vt == "truck":
                cls_counts["Trucks"] += 1
    return stopped, len(vehs), cls_counts


def _run_benchmark_episode(
    *,
    work_dir: Path,
    net_xml: Path,
    scenario: str,
    strategy: str,
    ambulances: List[Tuple[str, str, float]],
    sim_duration: int,
    gps_loss_window: Optional[Tuple[float, float]],
    seed: int,
) -> Dict[str, Any]:
    rou_xml = work_dir / f"{scenario}_s{seed}_shared.rou.xml"
    cfg_xml = work_dir / f"{scenario}_s{seed}_{strategy}.sumocfg"
    cfg_xml.write_text(
        f"""<configuration>
  <input>
    <net-file value="{net_xml}"/>
    <route-files value="{rou_xml}"/>
  </input>
  <time>
    <begin value="0"/>
    <end value="{sim_duration}"/>
    <step-length value="1.0"/>
  </time>
</configuration>
""",
        encoding="utf-8",
    )

    amb_ids = {a[0]: a for a in ambulances}
    amb_depart_t: Dict[str, float] = {}
    amb_arrive_t: Dict[str, float] = {}
    amb_wait_sec: Dict[str, float] = {a[0]: 0.0 for a in ambulances}

    normal_wait_acc: Dict[str, float] = {}
    cross_wait_acc: Dict[str, float] = {}
    queue_clear_samples: List[float] = []
    priority_active_sec = 0.0
    spillback_withheld = False

    sm = SignalStateMachine("JNC-SUMO")
    ns_green_phase = 0
    ns_yellow_phase = 1
    ew_green_phase = 2
    ew_yellow_phase = 3
    all_red_state_str: Optional[str] = None

    try:
        traci.start(["sumo", "-c", str(cfg_xml), "--no-warnings", "true", "--seed", str(seed)])
        logic = traci.trafficlight.getAllProgramLogics("C")[0]
        if len(logic.phases) >= 4:
            all_red_state_str = "r" * len(logic.phases[0].state)
            logic.phases[0].duration = 35.0
            logic.phases[1].duration = 3.0
            logic.phases[2].duration = 30.0
            logic.phases[3].duration = 3.0
            traci.trafficlight.setProgramLogic("C", logic)

        watching_clear_start: Optional[float] = None
        watching_edge: Optional[str] = None
        watching_ids: set = set()
        prev_phase_state: str = "NORMAL"

        for _ in range(sim_duration):
            traci.simulationStep()
            sim_t = traci.simulation.getTime()
            active_vehs = set(traci.vehicle.getIDList())

            for vid in active_vehs:
                if vid in amb_ids:
                    if vid not in amb_depart_t:
                        amb_depart_t[vid] = sim_t
                    edge = traci.vehicle.getRoadID(vid)
                    if edge in ("S_in", "W_in") and traci.vehicle.getSpeed(vid) < 0.5:
                        amb_wait_sec[vid] += 1.0
                else:
                    wt = traci.vehicle.getAccumulatedWaitingTime(vid)
                    normal_wait_acc[vid] = wt
                    if vid.startswith("we_"):
                        cross_wait_acc[vid] = wt

            for aid in list(amb_depart_t.keys()):
                if aid not in active_vehs and aid not in amb_arrive_t:
                    amb_arrive_t[aid] = sim_t

            gps_ok = True
            if gps_loss_window and gps_loss_window[0] <= sim_t <= gps_loss_window[1]:
                gps_ok = False

            best_req: Optional[Tuple[int, float, str, str, str]] = None
            for aid in amb_ids:
                if aid not in active_vehs:
                    continue
                edge = traci.vehicle.getRoadID(aid)
                if edge not in ("S_in", "W_in"):
                    continue
                pos = traci.vehicle.getLanePosition(aid)
                rem_m = max(0.0, 285.0 - pos)
                spd = max(4.0, traci.vehicle.getSpeed(aid))
                eta = rem_m / spd
                prio = 0 if aid == "amb_1" else 1
                app = "South" if edge == "S_in" else "West"
                cand = (prio, eta, aid, app, edge)
                if best_req is None or (cand[0], cand[1]) < (best_req[0], best_req[1]):
                    best_req = cand

            if strategy != "fixed_time":
                if best_req is not None:
                    _, eta_s, req_aid, req_app, req_edge = best_req
                    stopped_n, total_n, cls_counts = _count_stopped_classes(req_edge)
                    cross_edge = "W_in" if req_edge == "S_in" else "S_in"
                    cross_stopped, _, _ = _count_stopped_classes(cross_edge)
                    exit_edge = "N_out" if req_edge == "S_in" else "E_out"
                    ds_occ = float(traci.edge.getLastStepOccupancy(exit_edge)) * 100.0
                    cur_traci_phase = traci.trafficlight.getPhase("C")
                    cur_axis = "NS" if cur_traci_phase in (0, 1) else "EW"

                    if strategy == "reactive":
                        lead_s = 10.0 if eta_s <= 10.0 else None
                        ds_blocked = False
                    elif strategy == "predictive_math":
                        df_row = pd.DataFrame([{
                            "stopped_vehicle_count": stopped_n,
                            "bus_count": cls_counts["Buses"],
                            "truck_count": cls_counts["Trucks"],
                            "motorcycle_count": cls_counts["Two-wheelers"],
                            "usable_lanes": 2,
                            "downstream_occupancy_pct": ds_occ,
                        }])
                        pred_c = float(mathematical_baseline_predict(df_row)[0])
                        lead_s = compute_preparation_lead_time_sec(
                            predicted_clearance_sec=pred_c, uncertainty_high_sec=pred_c + 3.0
                        )
                        ds_blocked = ds_occ >= 80.0
                    elif strategy == "predictive_lgbm":
                        qc = queue_clearance_service.predict_from_camera_observation(
                            camera_available=True,
                            stopped_vehicle_count=stopped_n,
                            total_vehicle_count=total_n,
                            classes={**cls_counts, "Auto-rickshaws": None},
                            usable_lanes=2,
                            downstream_occupancy_pct=ds_occ,
                        )
                        lead_s = compute_preparation_lead_time_sec(
                            predicted_clearance_sec=qc.get("predicted_sec"),
                            uncertainty_high_sec=qc.get("uncertainty_high_sec"),
                        )
                        ds_blocked = ds_occ >= 80.0
                    else:  # adaptive_lgbm
                        qc = queue_clearance_service.predict_from_camera_observation(
                            camera_available=True,
                            stopped_vehicle_count=stopped_n,
                            total_vehicle_count=total_n,
                            classes={**cls_counts, "Auto-rickshaws": None},
                            usable_lanes=2,
                            downstream_occupancy_pct=ds_occ,
                        )
                        lead_s = compute_adaptive_lead_time_sec(
                            predicted_clearance_sec=qc.get("predicted_sec"),
                            uncertainty_high_sec=qc.get("uncertainty_high_sec"),
                            current_green_axis=cur_axis,
                            requested_approach=req_app,
                            cross_traffic_stopped=cross_stopped,
                            emergency_priority="P1" if req_aid == "amb_1" else "P2",
                            downstream_occupancy_pct=ds_occ,
                        )
                        ds_blocked = ds_occ >= 80.0

                    if ds_blocked:
                        spillback_withheld = True

                    sig = sm.step(
                        dt_sec=1.0,
                        request_active=True,
                        target_approach=req_app,
                        target_mission_id=req_aid,
                        arrival_eta_sec=eta_s,
                        lead_time_sec=lead_s,
                        downstream_blocked=ds_blocked,
                        gps_valid=gps_ok,
                    )
                else:
                    sig = sm.step(
                        dt_sec=1.0,
                        request_active=False,
                        target_approach=None,
                        target_mission_id=None,
                        arrival_eta_sec=None,
                        lead_time_sec=None,
                        gps_valid=gps_ok,
                    )

                # Apply authoritative SignalStateMachine output to SUMO TraCI
                if prev_phase_state == "ALL_RED" and sig.phase_state != "ALL_RED":
                    traci.trafficlight.setProgram("C", logic.programID)
                    if sig.phase_state == "NORMAL":
                        traci.trafficlight.setPhase("C", ns_green_phase if sig.active_green_axis == "NS" else ew_green_phase)

                if sig.phase_state == "YELLOW":
                    traci.trafficlight.setPhase("C", ns_yellow_phase if sig.active_green_axis == "NS" else ew_yellow_phase)
                elif sig.phase_state == "ALL_RED" and all_red_state_str:
                    traci.trafficlight.setRedYellowGreenState("C", all_red_state_str)
                elif sig.phase_state == "EMERGENCY_GREEN":
                    priority_active_sec += 1.0
                    target_p = ns_green_phase if sig.active_green_axis == "NS" else ew_green_phase
                    traci.trafficlight.setPhase("C", target_p)
                    if watching_clear_start is None and best_req is not None:
                        _, _, _, _, req_edge = best_req
                        s_cnt, _, _ = _count_stopped_classes(req_edge)
                        if s_cnt > 0:
                            watching_clear_start = sim_t
                            watching_edge = req_edge
                            watching_ids = {
                                v for v in traci.edge.getLastStepVehicleIDs(req_edge)
                                if traci.vehicle.getSpeed(v) < 0.5 and v not in amb_ids
                            }

                prev_phase_state = sig.phase_state

            if watching_clear_start is not None and watching_edge is not None:
                rem = watching_ids & set(traci.edge.getLastStepVehicleIDs(watching_edge))
                if not rem:
                    queue_clear_samples.append(sim_t - watching_clear_start)
                    watching_clear_start = None
                    watching_edge = None

            if len(amb_arrive_t) == len(amb_ids) and sim_t > max(amb_arrive_t.values()) + 20:
                break

        traci.close()
        completed = len(amb_arrive_t)
        journeys = [amb_arrive_t[a] - amb_depart_t[a] for a in amb_arrive_t if a in amb_depart_t]
        return {
            "scenario": scenario,
            "seed": seed,
            "strategy": strategy,
            "run_status": "COMPLETED" if completed == len(amb_ids) else "INCOMPLETE",
            "spillback_withheld": spillback_withheld,
            "ambulance_journey_time_sec": round(float(np.mean(journeys)), 2) if journeys else None,
            "ambulance_junction_wait_sec": round(float(np.mean(list(amb_wait_sec.values()))), 2),
            "normal_vehicle_avg_wait_sec": round(float(np.mean(list(normal_wait_acc.values()))), 2) if normal_wait_acc else 0.0,
            "queue_clearance_time_sec": round(float(np.mean(queue_clear_samples)), 2) if queue_clear_samples else None,
            "priority_active_duration_sec": round(priority_active_sec, 1),
            "cross_traffic_delay_sec": round(float(np.mean(list(cross_wait_acc.values()))), 2) if cross_wait_acc else 0.0,
            "mission_completion_rate_pct": round((completed / len(amb_ids)) * 100.0, 1),
            "safety_violations": sm.state.safety_violations,
        }
    except Exception as exc:
        try:
            traci.close()
        except Exception:
            pass
        return {
            "scenario": scenario,
            "seed": seed,
            "strategy": strategy,
            "run_status": f"FAILED: {exc}",
            "spillback_withheld": spillback_withheld,
            "ambulance_journey_time_sec": None,
            "ambulance_junction_wait_sec": None,
            "normal_vehicle_avg_wait_sec": None,
            "queue_clearance_time_sec": None,
            "priority_active_duration_sec": 0.0,
            "cross_traffic_delay_sec": None,
            "mission_completion_rate_pct": 0.0,
            "safety_violations": sm.state.safety_violations,
        }


def run_all_benchmarks(artifacts_dir: Path = ARTIFACTS_DIR) -> Dict[str, Any]:
    t0 = time.perf_counter()
    scenarios = [
        ("low_traffic", 360, 260, [("amb_1", "r_SN", 120.0)], "none", None, 320, 401),
        ("medium_traffic", 900, 380, [("amb_1", "r_SN", 120.0)], "none", None, 320, 402),
        ("heavy_traffic", 1450, 450, [("amb_1", "r_SN", 120.0)], "none", None, 360, 403),
        ("multiple_ambulances", 950, 380, [("amb_1", "r_SN", 110.0), ("amb_2", "r_SN", 200.0)], "none", None, 360, 404),
        ("conflicting_approaches", 850, 550, [("amb_1", "r_SN", 120.0), ("amb_2", "r_WE", 132.0)], "none", None, 340, 405),
        ("downstream_moderate", 900, 350, [("amb_1", "r_SN", 120.0)], "moderate", None, 360, 408),
        ("downstream_blocked", 950, 350, [("amb_1", "r_SN", 120.0)], "blocked", None, 360, 406),
        ("temporary_gps_loss", 900, 380, [("amb_1", "r_SN", 120.0)], "none", (132.0, 147.0), 340, 407),
    ]

    all_rows: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        net_xml = _build_network(tmp_dir, 2, 35, 30)

        for sc_name, f_sn, f_we, ambs, ds_mode, gps_loss, dur, base_seed in scenarios:
            for rep in range(2):
                seed = base_seed + rep * 100
                rou_xml = tmp_dir / f"{sc_name}_s{seed}_shared.rou.xml"
                _write_benchmark_routes(
                    rou_xml,
                    sim_duration=dur,
                    flow_sn_vph=f_sn,
                    flow_we_vph=f_we,
                    ambulances=ambs,
                    downstream_mode=ds_mode,
                    seed=seed,
                )
                for strat in STRATEGIES:
                    res = _run_benchmark_episode(
                        work_dir=tmp_dir,
                        net_xml=net_xml,
                        scenario=sc_name,
                        strategy=strat,
                        ambulances=ambs,
                        sim_duration=dur,
                        gps_loss_window=gps_loss,
                        seed=seed,
                    )
                    all_rows.append(res)
            print(f"[bench] Finished scenario {sc_name} (2 seeds x 5 strategies)")

    df = pd.DataFrame(all_rows)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(artifacts_dir / "phase_i_benchmark_results.csv", index=False)

    summary_by_strategy: Dict[str, Dict[str, Any]] = {}
    for strat in STRATEGIES:
        sub = df[df["strategy"] == strat]
        ok = sub[sub["run_status"] == "COMPLETED"]
        summary_by_strategy[strat] = {
            "total_runs": int(len(sub)),
            "completed_runs": int(len(ok)),
            "incomplete_or_failed_runs": int(len(sub) - len(ok)),
            "completion_rate_pct": round((len(ok) / max(1, len(sub))) * 100.0, 1),
            "avg_ambulance_journey_time_sec": round(float(ok["ambulance_journey_time_sec"].mean()), 2) if len(ok) else None,
            "median_ambulance_journey_time_sec": round(float(ok["ambulance_journey_time_sec"].median()), 2) if len(ok) else None,
            "std_ambulance_journey_time_sec": round(float(ok["ambulance_journey_time_sec"].std(ddof=0)), 2) if len(ok) else None,
            "avg_ambulance_junction_wait_sec": round(float(ok["ambulance_junction_wait_sec"].mean()), 2) if len(ok) else None,
            "avg_normal_vehicle_wait_sec": round(float(ok["normal_vehicle_avg_wait_sec"].mean()), 2) if len(ok) else None,
            "avg_cross_traffic_delay_sec": round(float(ok["cross_traffic_delay_sec"].mean()), 2) if len(ok) else None,
            "median_cross_traffic_delay_sec": round(float(ok["cross_traffic_delay_sec"].median()), 2) if len(ok) else None,
            "total_safety_violations": int(sub["safety_violations"].sum()),
        }

    # Plot trade-off: Ambulance Journey Time vs Cross-Traffic Delay
    plots_dir = artifacts_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    labels = ["Fixed Time", "Reactive", "Predictive Math", "Predictive LGBM", "Adaptive LGBM"]
    amb_j = [summary_by_strategy[s]["avg_ambulance_journey_time_sec"] or 0.0 for s in STRATEGIES]
    cross_d = [summary_by_strategy[s]["avg_cross_traffic_delay_sec"] or 0.0 for s in STRATEGIES]
    x = np.arange(len(labels))
    w = 0.35
    ax.bar(x - w / 2, amb_j, w, label="Avg Ambulance Journey Time (s)", color="#00875A")
    ax.bar(x + w / 2, cross_d, w, label="Avg Cross-Traffic Delay (s)", color="#D97706")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=10)
    ax.set_ylabel("Seconds (lower is better)")
    ax.set_title("Phase I.1 Trade-off: Ambulance Journey vs Cross-Traffic Delay (SUMO)")
    ax.legend()
    ax.grid(axis="y", alpha=0.25)
    plot_path = plots_dir / "phase_i_benchmark_comparison.png"
    fig.tight_layout()
    fig.savefig(plot_path, dpi=140)
    plt.close(fig)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_sec": round(time.perf_counter() - t0, 2),
        "simulation_engine": "Eclipse SUMO 1.28.0 + TraCI (Authoritative SignalStateMachine)",
        "real_world_signals_connected": False,
        "summary_by_strategy": summary_by_strategy,
        "runs": all_rows,
        "plot": plot_path.name,
    }
    (artifacts_dir / "phase_i_benchmark_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Phase I.1 5-way multi-seed SUMO signal benchmark")
    parser.add_argument("--artifacts", default=str(ARTIFACTS_DIR))
    args = parser.parse_args()
    run_all_benchmarks(Path(args.artifacts))
