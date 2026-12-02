"""
ScheduleFlow: Bidirectional Dataset <-> Supabase (PostgreSQL) Sync Utility.

Seeds Dynamic_Workflow_Scheduling_Dataset.csv + Enterprise Roster into Supabase,
and pulls live updates (removed workers, availability changes, reassigned nodes)
back into the local CSV dataset.

Usage:
    python sync_dataset_supabase.py --push-csv
    python sync_dataset_supabase.py --pull-csv
"""

import argparse
import csv
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR / "Dynamic_Workflow_Scheduling_Dataset.csv"
ENV_PATH = BASE_DIR / ".env"

DEFAULT_MANAGERS = [
    {
        "id": "mgr1", "name": "Sarah Jenkins", "team_id": "team1",
        "team_name": "Team Alpha (Cloud Ops)", "phone": "+1 (555) 234-8901",
        "availability": "Available", "completion_rate": "98.2%",
        "fill_rate": "100%", "sla_score": "9.8/10"
    },
    {
        "id": "mgr2", "name": "David Chen", "team_id": "team2",
        "team_name": "Team Beta (Edge Systems)", "phone": "+1 (555) 345-6789",
        "availability": "Available", "completion_rate": "95.4%",
        "fill_rate": "96%", "sla_score": "9.4/10"
    },
    {
        "id": "mgr3", "name": "Elena Rostova", "team_id": "team3",
        "team_name": "Team Gamma (Hybrid & Security)", "phone": "+1 (555) 456-7890",
        "availability": "On-Call", "completion_rate": "96.8%",
        "fill_rate": "98%", "sla_score": "9.6/10"
    },
]

DEFAULT_WORKERS = [
    {"id": "w1", "name": "Alex Morgan", "team_id": "team1", "mgr_id": "mgr1", "role": "Senior Cloud Engineer", "trust_score": 0.95, "mips": 17744, "availability": "Available", "phone": "+1 (555) 101-0001", "assigned_node": 1, "execution_environment": "Cloud", "is_active": True},
    {"id": "w2", "name": "Maya Lin", "team_id": "team1", "mgr_id": "mgr1", "role": "DevOps Specialist", "trust_score": 0.89, "mips": 15548, "availability": "Available", "phone": "+1 (555) 101-0002", "assigned_node": 4, "execution_environment": "Cloud", "is_active": True},
    {"id": "w3", "name": "Jordan Hayes", "team_id": "team1", "mgr_id": "mgr1", "role": "Backend Reliability", "trust_score": 0.92, "mips": 14132, "availability": "Available", "phone": "+1 (555) 101-0003", "assigned_node": 1, "execution_environment": "Cloud", "is_active": True},
    {"id": "w4", "name": "Chloe Bennett", "team_id": "team1", "mgr_id": "mgr1", "role": "Cloud Architect", "trust_score": 0.96, "mips": 18006, "availability": "On Leave", "phone": "+1 (555) 101-0004", "assigned_node": 4, "execution_environment": "Cloud", "is_active": True},
    {"id": "w5", "name": "Liam Davies", "team_id": "team2", "mgr_id": "mgr2", "role": "Edge Hardware Tech", "trust_score": 0.88, "mips": 12255, "availability": "Available", "phone": "+1 (555) 202-0005", "assigned_node": 2, "execution_environment": "Edge", "is_active": True},
    {"id": "w6", "name": "Sofia Rodriguez", "team_id": "team2", "mgr_id": "mgr2", "role": "Field Operations", "trust_score": 0.85, "mips": 11559, "availability": "Available", "phone": "+1 (555) 202-0006", "assigned_node": 3, "execution_environment": "Edge", "is_active": True},
    {"id": "w7", "name": "Marcus Bell", "team_id": "team2", "mgr_id": "mgr2", "role": "Edge Computing Lead", "trust_score": 0.91, "mips": 14894, "availability": "Available", "phone": "+1 (555) 202-0007", "assigned_node": 2, "execution_environment": "Edge", "is_active": True},
    {"id": "w8", "name": "Zoe Adams", "team_id": "team2", "mgr_id": "mgr2", "role": "Sensor Integration", "trust_score": 0.84, "mips": 10122, "availability": "Available", "phone": "+1 (555) 202-0008", "assigned_node": 3, "execution_environment": "Edge", "is_active": True},
    {"id": "w9", "name": "Daniel Kim", "team_id": "team3", "mgr_id": "mgr3", "role": "Security Compliance", "trust_score": 0.94, "mips": 17097, "availability": "Available", "phone": "+1 (555) 303-0009", "assigned_node": 5, "execution_environment": "Hybrid", "is_active": True},
    {"id": "w10", "name": "Priya Patel", "team_id": "team3", "mgr_id": "mgr3", "role": "Hybrid Infrastructure", "trust_score": 0.93, "mips": 16500, "availability": "Available", "phone": "+1 (555) 303-0010", "assigned_node": 5, "execution_environment": "Hybrid", "is_active": True},
    {"id": "w11", "name": "Lucas Scott", "team_id": "team3", "mgr_id": "mgr3", "role": "Network Auditor", "trust_score": 0.87, "mips": 13543, "availability": "Available", "phone": "+1 (555) 303-0011", "assigned_node": 5, "execution_environment": "Hybrid", "is_active": True},
    {"id": "w12", "name": "Grace Hopper Jr", "team_id": "team3", "mgr_id": "mgr3", "role": "Automation Analyst", "trust_score": 0.97, "mips": 19232, "availability": "Available", "phone": "+1 (555) 303-0012", "assigned_node": 5, "execution_environment": "Hybrid", "is_active": True},
]


DEFAULT_SUPABASE_URL = "https://tshkisxwleejszjrhrsj.supabase.co"


def load_env_config() -> Dict[str, str]:
    """Read SUPABASE_URL and SUPABASE_KEY from environment or .env."""
    cfg = {
        "url": os.environ.get("SUPABASE_URL", "").strip().rstrip("/"),
        "key": os.environ.get("SUPABASE_KEY", "").strip(),
    }
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k == "SUPABASE_URL" and not cfg["url"]:
                cfg["url"] = v.rstrip("/")
            elif k == "SUPABASE_KEY" and not cfg["key"]:
                cfg["key"] = v
    if not cfg["url"]:
        cfg["url"] = DEFAULT_SUPABASE_URL
    if not cfg["key"]:
        raise RuntimeError(
            "Missing SUPABASE_KEY. Set it in environment or .env."
        )
    return cfg


def supabase_request(
    cfg: Dict[str, str],
    method: str,
    endpoint: str,
    payload: Any = None,
    upsert: bool = False,
) -> Any:
    """Execute HTTP REST call against Supabase PostgREST."""
    url = f"{cfg['url']}/rest/v1/{endpoint}"
    headers = {
        "apikey": cfg["key"],
        "Authorization": f"Bearer {cfg['key']}",
        "Content-Type": "application/json",
    }
    if upsert:
        headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Supabase HTTP {exc.code} on {endpoint}: {err_body}") from exc


def push_csv_to_supabase(cfg: Dict[str, str], batch_size: int = 250) -> None:
    """Seed managers, workers, and Dynamic_Workflow_Scheduling_Dataset.csv into Supabase."""
    print("Upserting 3 managers...")
    supabase_request(cfg, "POST", "managers", DEFAULT_MANAGERS, upsert=True)

    print("Upserting 12 workers...")
    supabase_request(cfg, "POST", "workers", DEFAULT_WORKERS, upsert=True)

    env_worker_map = {"Cloud": "w1", "Edge": "w5", "Hybrid": "w9"}
    tasks: List[Dict[str, Any]] = []
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            env = row["Execution_Environment"]
            tasks.append({
                "task_record_id": row["Task_Record_ID"],
                "task_length_mi": int(row["Task_Length_MI"]),
                "task_priority": int(row["Task_Priority"]),
                "task_dependency_level": int(row["Task_Dependency_Level"]),
                "task_arrival_time": float(row["Task_Arrival_Time"]),
                "cpu_utilization": float(row["CPU_Utilization"]),
                "memory_usage": float(row["Memory_Usage"]),
                "queue_length": int(row["Queue_Length"]),
                "node_trust_score": float(row["Node_Trust_Score"]),
                "node_processing_speed_mips": int(row["Node_Processing_Speed_MIPS"]),
                "system_load_level": row["System_Load_Level"],
                "execution_environment": env,
                "assigned_node": int(row["Assigned_Node"]),
                "assigned_worker_id": env_worker_map.get(env, "w1"),
            })

    print(f"Uploading {len(tasks)} workflow tasks in batches of {batch_size}...")
    for i in range(0, len(tasks), batch_size):
        chunk = tasks[i : i + batch_size]
        supabase_request(cfg, "POST", "workflow_tasks", chunk, upsert=True)
        print(f"  Synced {min(i + batch_size, len(tasks))}/{len(tasks)} tasks")

    print("Sync complete: CSV dataset and roster stored in Supabase.")


def pull_supabase_to_csv(cfg: Dict[str, str]) -> None:
    """Pull updated workflow_tasks from Supabase and write back to CSV."""
    rows: List[Dict[str, Any]] = []
    offset = 0
    limit = 1000
    while True:
        batch = supabase_request(
            cfg,
            "GET",
            f"workflow_tasks?select=*&order=task_record_id.asc&limit={limit}&offset={offset}",
        )
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < limit:
            break
        offset += limit

    if not rows:
        print("No rows found in Supabase workflow_tasks table.")
        return

    fieldnames = [
        "Task_Record_ID", "Task_Length_MI", "Task_Priority", "Task_Dependency_Level",
        "Task_Arrival_Time", "CPU_Utilization", "Memory_Usage", "Queue_Length",
        "Node_Trust_Score", "Node_Processing_Speed_MIPS", "System_Load_Level",
        "Execution_Environment", "Assigned_Node",
    ]
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({
                "Task_Record_ID": r["task_record_id"],
                "Task_Length_MI": r["task_length_mi"],
                "Task_Priority": r["task_priority"],
                "Task_Dependency_Level": r["task_dependency_level"],
                "Task_Arrival_Time": r["task_arrival_time"],
                "CPU_Utilization": r["cpu_utilization"],
                "Memory_Usage": r["memory_usage"],
                "Queue_Length": r["queue_length"],
                "Node_Trust_Score": r["node_trust_score"],
                "Node_Processing_Speed_MIPS": r["node_processing_speed_mips"],
                "System_Load_Level": r["system_load_level"],
                "Execution_Environment": r["execution_environment"],
                "Assigned_Node": r["assigned_node"],
            })

    print(f"Pulled {len(rows)} live rows from Supabase into {CSV_PATH.name}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="ScheduleFlow Supabase Dataset Sync")
    parser.add_argument("--push-csv", action="store_true", help="Upload CSV & roster to Supabase")
    parser.add_argument("--pull-csv", action="store_true", help="Download Supabase changes to CSV")
    args = parser.parse_args()

    cfg = load_env_config()
    if args.push_csv:
        push_csv_to_supabase(cfg)
    elif args.pull_csv:
        pull_supabase_to_csv(cfg)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
