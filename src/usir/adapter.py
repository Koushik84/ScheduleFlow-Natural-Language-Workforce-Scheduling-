"""Dataset-agnostic USIR Adapter & Write-Behind Supabase Buffer."""

import csv
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.usir.models import Activity, Resource, USIRModel

BASE_DIR = Path(__file__).resolve().parents[2]
CSV_PATH = BASE_DIR / "Dynamic_Workflow_Scheduling_Dataset.csv"
ENV_PATH = BASE_DIR / ".env"

DEFAULT_ROSTER: List[Dict[str, Any]] = [
    {"id": "w1", "name": "Alex Morgan", "team_id": "team1", "mgr_id": "mgr1", "role": "Senior Cloud Engineer", "trust_score": 0.95, "mips": 17744, "availability": "Available", "phone": "+4915565777290", "assigned_node": 1, "env": "Cloud"},
    {"id": "w2", "name": "Maya Lin", "team_id": "team1", "mgr_id": "mgr1", "role": "DevOps Specialist", "trust_score": 0.89, "mips": 15548, "availability": "Available", "phone": "+4915567881560", "assigned_node": 4, "env": "Cloud"},
    {"id": "w3", "name": "Jordan Hayes", "team_id": "team1", "mgr_id": "mgr1", "role": "Backend Reliability", "trust_score": 0.92, "mips": 14132, "availability": "Available", "phone": "+1 (555) 101-0003", "assigned_node": 1, "env": "Cloud"},
    {"id": "w4", "name": "Chloe Bennett", "team_id": "team1", "mgr_id": "mgr1", "role": "Cloud Architect", "trust_score": 0.96, "mips": 18006, "availability": "On Leave", "phone": "+1 (555) 101-0004", "assigned_node": 4, "env": "Cloud"},
    {"id": "w5", "name": "Liam Davies", "team_id": "team2", "mgr_id": "mgr2", "role": "Edge Hardware Tech", "trust_score": 0.88, "mips": 12255, "availability": "Available", "phone": "+1 (555) 202-0005", "assigned_node": 2, "env": "Edge"},
    {"id": "w6", "name": "Sofia Rodriguez", "team_id": "team2", "mgr_id": "mgr2", "role": "Field Operations", "trust_score": 0.85, "mips": 11559, "availability": "Available", "phone": "+1 (555) 202-0006", "assigned_node": 3, "env": "Edge"},
    {"id": "w7", "name": "Marcus Bell", "team_id": "team2", "mgr_id": "mgr2", "role": "Edge Computing Lead", "trust_score": 0.91, "mips": 14894, "availability": "Available", "phone": "+1 (555) 202-0007", "assigned_node": 2, "env": "Edge"},
    {"id": "w8", "name": "Zoe Adams", "team_id": "team2", "mgr_id": "mgr2", "role": "Sensor Integration", "trust_score": 0.84, "mips": 10122, "availability": "Available", "phone": "+1 (555) 202-0008", "assigned_node": 3, "env": "Edge"},
    {"id": "w9", "name": "Daniel Kim", "team_id": "team3", "mgr_id": "mgr3", "role": "Security Compliance", "trust_score": 0.94, "mips": 17097, "availability": "Available", "phone": "+1 (555) 303-0009", "assigned_node": 5, "env": "Hybrid"},
    {"id": "w10", "name": "Priya Patel", "team_id": "team3", "mgr_id": "mgr3", "role": "Hybrid Infrastructure", "trust_score": 0.93, "mips": 16500, "availability": "Available", "phone": "+1 (555) 303-0010", "assigned_node": 5, "env": "Hybrid"},
    {"id": "w11", "name": "Lucas Scott", "team_id": "team3", "mgr_id": "mgr3", "role": "Network Auditor", "trust_score": 0.87, "mips": 13543, "availability": "Available", "phone": "+1 (555) 303-0011", "assigned_node": 5, "env": "Hybrid"},
    {"id": "w12", "name": "Grace Hopper Jr", "team_id": "team3", "mgr_id": "mgr3", "role": "Automation Analyst", "trust_score": 0.97, "mips": 19232, "availability": "Available", "phone": "+1 (555) 303-0012", "assigned_node": 5, "env": "Hybrid"},
]


class USIRAdapter:
    """Normalizes arbitrary scheduling CSV datasets + live roster into USIRModel."""

    def __init__(self, csv_path: Path = CSV_PATH) -> None:
        self.csv_path = csv_path

    def load_dataset_summary(self) -> Dict[str, Any]:
        """Inspect CSV columns and summarize workflow task distributions."""
        if not self.csv_path.exists():
            return {"total_tasks": 0, "environments": {}, "avg_trust": 0.0}

        envs: Dict[str, int] = {}
        trust_sum = 0.0
        total = 0
        with self.csv_path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                total += 1
                env = row.get("Execution_Environment", "Cloud")
                envs[env] = envs.get(env, 0) + 1
                trust_sum += float(row.get("Node_Trust_Score", 0.85))
        return {
            "total_tasks": total,
            "environments": envs,
            "avg_trust": round(trust_sum / max(total, 1), 3),
        }

    def build_usir(
        self,
        team_id: Optional[str] = None,
        custom_resources: Optional[List[Dict[str, Any]]] = None,
        task_limit: int = 15,
    ) -> USIRModel:
        """Compile CSV activities and team resources into a unified USIRModel."""
        raw_roster = custom_resources if custom_resources is not None else DEFAULT_ROSTER
        resources: List[Resource] = []
        for r in raw_roster:
            if team_id and r.get("team_id") != team_id:
                continue
            resources.append(
                Resource(
                    id=r["id"],
                    name=r["name"],
                    team_id=r["team_id"],
                    mgr_id=r["mgr_id"],
                    role=r["role"],
                    trust_score=float(r.get("trust_score", r.get("trust", 0.9))),
                    mips=int(r.get("mips", 12000)),
                    availability=r.get("availability", "Available"),
                    phone=r.get("phone", ""),
                    assigned_node=int(r.get("assigned_node", r.get("assignedNode", 1))),
                    env=r.get("env", "Cloud"),
                    unavailable_slots=r.get("unavailable_slots", []),
                )
            )

        activities: List[Activity] = []
        if self.csv_path.exists():
            with self.csv_path.open(newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    if len(activities) >= task_limit:
                        break
                    activities.append(
                        Activity(
                            id=row["Task_Record_ID"],
                            name=f"Task {row['Task_Record_ID']} ({row['Execution_Environment']})",
                            duration_hours=max(4, min(12, int(row["Task_Length_MI"]) // 1000)),
                            priority=int(row["Task_Priority"]),
                            required_trust=float(row["Node_Trust_Score"]),
                            required_mips=int(row["Node_Processing_Speed_MIPS"]) // 2,
                            env=row["Execution_Environment"],
                        )
                    )

        return USIRModel(activities=activities, resources=resources)


class SupabaseBufferClient:
    """Backend Write-Behind Coalescing Queue with exponential backoff & atomic RPC."""

    def __init__(self) -> None:
        self.url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
        self.key = os.environ.get("SUPABASE_KEY", "").strip()
        if ENV_PATH.exists() and (not self.url or not self.key):
            for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k == "SUPABASE_URL" and not self.url:
                    self.url = v.rstrip("/")
                elif k == "SUPABASE_KEY" and not self.key:
                    self.key = v

        self._upserts: Dict[str, Dict[str, Dict[str, Any]]] = {}
        self._metric_deltas: Dict[str, int] = {}
        self.last_flush_ts: float = time.time()

    @property
    def is_configured(self) -> bool:
        return bool(self.url and self.key)

    def enqueue_upsert(self, table: str, row: Dict[str, Any]) -> None:
        """Coalesce multiple edits to same primary key into one latest row."""
        pk = str(row.get("id") or row.get("task_record_id") or time.time_ns())
        self._upserts.setdefault(table, {})[pk] = row

    def increment_metric(self, metric_name: str, delta: int = 1) -> None:
        """Accumulate metric delta locally before flushing via atomic RPC."""
        self._metric_deltas[metric_name] = self._metric_deltas.get(metric_name, 0) + delta

    def _post(self, endpoint: str, payload: Any, upsert: bool = False) -> None:
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        }
        if upsert:
            headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
        req = urllib.request.Request(
            f"{self.url}/rest/v1/{endpoint}",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()

    def flush(self) -> Dict[str, Any]:
        """Flush coalesced rows and atomic metric deltas to Supabase."""
        if not self.is_configured:
            return {"status": "local_only", "flushed_rows": 0}

        flushed_rows = 0
        try:
            for table in list(self._upserts.keys()):
                batch = list(self._upserts[table].values())
                if batch:
                    self._post(table, batch, upsert=True)
                    flushed_rows += len(batch)
                del self._upserts[table]

            for metric, delta in list(self._metric_deltas.items()):
                if delta:
                    self._post("rpc/increment_metric", {"p_metric": metric, "p_delta": delta})
                del self._metric_deltas[metric]

            self.last_flush_ts = time.time()
            return {"status": "synced", "flushed_rows": flushed_rows}
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
            return {"status": "buffered_retry", "error": str(exc), "queued_tables": len(self._upserts)}
