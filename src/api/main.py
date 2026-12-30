"""ScheduleFlow FastAPI Server: Connects 3-Tier UI, LLM Guardrails, OR-Tools CP-SAT, USIR & Dispatch."""

from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
import urllib.error
import urllib.parse
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from xml.sax.saxutils import escape as xml_escape
from pydantic import BaseModel

from src.dispatch.notifier import OutboundDispatcher
from src.parser.llm_parser import ConstraintExtractor
from src.parser.shield import AdversarialShield
from src.solver.cpsat_solver import ScheduleCPSATSolver
from src.usir.adapter import DEFAULT_ROSTER, SupabaseBufferClient, USIRAdapter
from src.usir.models import SolverResult
from src.voice.deepgram_engine import DeepgramVoiceEngine

BASE_DIR = Path(__file__).resolve().parents[2]
INDEX_HTML = BASE_DIR / "index.html"
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="ScheduleFlow Enterprise API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

usir_adapter = USIRAdapter()
db_buffer = SupabaseBufferClient()
extractor = ConstraintExtractor()
solver = ScheduleCPSATSolver()
dispatcher = OutboundDispatcher(db_buffer)
voice_engine = DeepgramVoiceEngine()


class SolveRequest(BaseModel):
    prompt: str
    team_id: Optional[str] = "team1"
    workers: Optional[List[Dict[str, Any]]] = None
    dispatch_alerts: bool = True
    gemini_api_key: Optional[str] = None


class AgentRequest(BaseModel):
    text: str
    role: Literal["admin", "manager", "worker"] = "manager"
    team_id: Optional[str] = "team1"


class WorkerDispatchResponse(BaseModel):
    worker_id: str
    day: str
    shift: str
    decision: Literal["ACCEPTED", "DECLINED"]
    prompt: str = "Maintain team shift coverage"
    team_id: str = "team1"
    workers: Optional[List[Dict[str, Any]]] = None


class DirectDispatchTestRequest(BaseModel):
    phones: List[str]
    channel: Literal["sms", "call", "both"] = "both"
    message: str = "ScheduleFlow Alert: You are assigned Friday Evening Shift (8PM-4AM). Reply YES or press 1 to accept, 2 to decline."


class VoiceTTSRequest(BaseModel):
    text: str
    model: str = "aura-asteria-en"


@app.get("/")
def serve_ui() -> FileResponse:
    """Serve the unified 3-Tier RBAC PWA UI with no-cache so app updates reflect immediately."""
    return FileResponse(INDEX_HTML, headers={"Cache-Control": "no-cache, must-revalidate"})


@app.get("/manifest.json")
def serve_manifest() -> FileResponse:
    """Serve PWA Web App Manifest."""
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def serve_service_worker() -> FileResponse:
    """Serve PWA Service Worker from root scope."""
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/icons/{icon_name}")
def serve_icon(icon_name: str) -> FileResponse:
    """Serve PWA app icon PNGs."""
    safe_name = Path(icon_name).name
    return FileResponse(STATIC_DIR / "icons" / safe_name, media_type="image/png")


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "solver": "Google OR-Tools CP-SAT",
        "supabase_configured": db_buffer.is_configured,
        "gemini_configured": bool(extractor.api_key),
        "twilio_configured": dispatcher.twilio_configured,
        "deepgram_configured": voice_engine.configured,
    }


@app.get("/api/usir/summary")
def usir_summary() -> Dict[str, Any]:
    """Return live schema-profiled metrics from Dynamic_Workflow_Scheduling_Dataset.csv."""
    return usir_adapter.load_dataset_summary()


@app.post("/api/solve", response_model=SolverResult)
def solve_schedule(req: SolveRequest) -> SolverResult:
    """Run Shield -> Constraint Extractor -> OR-Tools CP-SAT -> MUC / Outbound Dispatch."""
    usir = usir_adapter.build_usir(team_id=req.team_id, custom_resources=req.workers)
    valid_names = [r.name for r in usir.resources]

    parsed = extractor.parse(req.prompt, valid_names=valid_names, api_key_override=req.gemini_api_key)
    if not parsed.is_valid or parsed.confusion_detected:
        return SolverResult(
            status="BLOCKED",
            solve_time_ms=0.0,
            summary=parsed.clarification_prompt or "Input rejected by Anti-Confusion Shield.",
        )

    usir.constraints = parsed.constraints
    result = solver.solve(usir)
    db_buffer.increment_metric("solver_runs", 1)

    if result.status in ("OPTIMAL", "FEASIBLE") and req.dispatch_alerts:
        result.dispatched_alerts = dispatcher.dispatch_assignments(result.assignments, usir.resources)
    else:
        db_buffer.flush()

    return result


@app.post("/api/agent")
def multimodal_agent(req: AgentRequest) -> Dict[str, Any]:
    """Validate text/voice input through Adversarial Shield + Constraint Extractor."""
    usir = usir_adapter.build_usir(team_id=req.team_id)
    valid_names = [r.name for r in usir.resources]
    shield = AdversarialShield.validate(req.text, valid_names=valid_names)
    if shield.blocked:
        return {"blocked": True, "reply": shield.reason, "thinking": shield.thinking}

    parsed = extractor.parse(req.text, valid_names=valid_names)
    return {
        "blocked": False,
        "thinking": parsed.thinking,
        "constraints": [c.model_dump() for c in parsed.constraints],
        "reply": f"Validated {len(parsed.constraints)} constraint(s) for {req.role} ({req.team_id}).",
    }


@app.post("/api/dispatch/respond", response_model=SolverResult)
def handle_worker_dispatch_response(req: WorkerDispatchResponse) -> SolverResult:
    """Closed-Loop: If worker declines shift via SMS/IVR, mark slot unavailable & re-solve."""
    roster = [dict(w) for w in (req.workers or DEFAULT_ROSTER)]
    if req.decision == "DECLINED":
        slot = f"{req.day}:{req.shift}"
        for w in roster:
            if w["id"] == req.worker_id:
                slots = list(w.get("unavailable_slots", []))
                if slot not in slots:
                    slots.append(slot)
                w["unavailable_slots"] = slots
        db_buffer.enqueue_upsert(
            "dataset_sync_audit",
            {
                "id": f"aud_decl_{req.worker_id}_{req.day}",
                "actor_role": f"Worker ({req.worker_id})",
                "action_type": "SHIFT_DECLINED_AUTO_RESOLVE",
                "target_id": req.worker_id,
                "details": f"Declined {slot}; triggered CP-SAT replacement re-solve.",
            },
        )

    usir = usir_adapter.build_usir(team_id=req.team_id, custom_resources=roster)
    parsed = extractor.parse(req.prompt, valid_names=[r.name for r in usir.resources])
    usir.constraints = parsed.constraints
    result = solver.solve(usir)
    if result.status in ("OPTIMAL", "FEASIBLE"):
        result.dispatched_alerts = dispatcher.dispatch_assignments(result.assignments, usir.resources)
    return result


@app.post("/api/dispatch/test")
def test_sms_and_call(req: DirectDispatchTestRequest) -> Dict[str, Any]:
    """Send test SMS and/or automated IVR voice call to specified phone numbers."""
    results: List[Dict[str, Any]] = []
    for raw_phone in req.phones:
        phone = raw_phone.strip()
        if not phone:
            continue
        if req.channel in ("sms", "both"):
            results.append(dispatcher.send_sms(phone, req.message))
        if req.channel in ("call", "both"):
            results.append(dispatcher.place_call(phone, req.message))
    return {
        "twilio_live": dispatcher.twilio_configured,
        "count": len(results),
        "results": results,
    }


@app.api_route("/api/dispatch/twiml", methods=["GET", "POST"])
def render_scheduleflow_twiml(
    text: str = "Hello from ScheduleFlow Workforce Scheduling. Your Friday Evening shift from 8 PM to 4 AM is assigned.",
    phone: str = "",
) -> Response:
    """Dynamic TwiML XML endpoint for ScheduleFlow project voice dialogs with live keypad webhook."""
    safe_text = xml_escape(text)
    action_url = "/api/dispatch/ivr-input"
    if phone:
        action_url = f"/api/dispatch/ivr-input?phone={urllib.parse.quote(phone)}"
    twiml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Gather numDigits="1" timeout="7" action="{xml_escape(action_url)}" method="POST">'
        f'<Say voice="alice">{safe_text}</Say>'
        '<Say voice="alice">Press 1 to accept and confirm your shift, or press 2 to decline and trigger automatic replacement.</Say>'
        "</Gather>"
        '<Say voice="alice">No key was pressed. Goodbye from ScheduleFlow.</Say>'
        "</Response>"
    )
    return Response(content=twiml, media_type="application/xml")


@app.post("/api/dispatch/ivr-input")
async def handle_twilio_ivr_keypad(request: Request, phone: str = "") -> Response:
    """Twilio Gather webhook: receives Digits=1 (Accept) or Digits=2 (Decline) and updates Supabase live."""
    raw_body = (await request.body()).decode("utf-8", errors="replace")
    form = urllib.parse.parse_qs(raw_body)
    digits = (form.get("Digits", [""])[0] or "").strip()
    called_phone = (phone or form.get("To", [""])[0] or form.get("Called", [""])[0] or "").strip()

    matched_worker = next(
        (w for w in DEFAULT_ROSTER if w.get("phone", "").replace(" ", "") == called_phone.replace(" ", "")),
        None,
    )
    worker_id = matched_worker["id"] if matched_worker else "w2"
    worker_name = matched_worker["name"] if matched_worker else (called_phone or "Worker")
    ts = int(datetime.now(timezone.utc).timestamp() * 1000)

    if digits == "1":
        db_buffer.enqueue_upsert("workers", {"id": worker_id, "availability": "Available"})
        db_buffer.enqueue_upsert(
            "message_logs",
            {
                "id": f"ivr_acc_{ts}",
                "recipient": f"{worker_name} ({called_phone})",
                "message_text": f"[IVR CONFIRMED · Key 1] {worker_name} pressed 1 to ACCEPT shift via live phone call.",
            },
        )
        db_buffer.enqueue_upsert(
            "dataset_sync_audit",
            {
                "id": f"aud_ivr_acc_{ts}",
                "actor_role": f"Worker ({worker_name})",
                "action_type": "IVR_SHIFT_ACCEPTED",
                "target_id": worker_id,
                "details": f"Pressed 1 on live Twilio call ({called_phone}). Shift confirmed in Supabase.",
            },
        )
        db_buffer.increment_metric("ivr_confirmed", 1)
        db_buffer.flush()
        reply_twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Say voice="alice">Thank you {xml_escape(worker_name)}. Your shift is confirmed and updated live in ScheduleFlow. Goodbye.</Say>'
            "</Response>"
        )
    elif digits == "2":
        db_buffer.enqueue_upsert("workers", {"id": worker_id, "availability": "Unavailable"})
        db_buffer.enqueue_upsert(
            "message_logs",
            {
                "id": f"ivr_dec_{ts}",
                "recipient": f"{worker_name} ({called_phone})",
                "message_text": f"[IVR DECLINED · Key 2] {worker_name} pressed 2 to DECLINE shift. Marked Unavailable & replacement triggered.",
            },
        )
        db_buffer.enqueue_upsert(
            "dataset_sync_audit",
            {
                "id": f"aud_ivr_dec_{ts}",
                "actor_role": f"Worker ({worker_name})",
                "action_type": "IVR_SHIFT_DECLINED",
                "target_id": worker_id,
                "details": f"Pressed 2 on live Twilio call ({called_phone}). Marked Unavailable for CP-SAT replacement.",
            },
        )
        db_buffer.increment_metric("ivr_declined", 1)
        db_buffer.flush()
        reply_twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            f'<Say voice="alice">Understood {xml_escape(worker_name)}. You are marked unavailable and ScheduleFlow is assigning a replacement worker now. Goodbye.</Say>'
            "</Response>"
        )
    else:
        reply_twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            '<Say voice="alice">Invalid key pressed. Please check your ScheduleFlow app. Goodbye.</Say>'
            "</Response>"
        )

    return Response(content=reply_twiml, media_type="application/xml")


@app.post("/api/voice/tts")
def deepgram_tts(req: VoiceTTSRequest) -> Response:
    """Synthesize realistic speech via Deepgram Aura TTS (returns MP3 audio)."""
    if not voice_engine.configured:
        raise HTTPException(status_code=503, detail="DEEPGRAM_API_KEY not configured in .env")
    clean_text = req.text.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Text is required")
    try:
        audio_bytes = voice_engine.synthesize_speech(clean_text, model=req.model)
        return Response(content=audio_bytes, media_type="audio/mpeg")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=exc.code, detail=f"Deepgram TTS error: {err_body}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Deepgram TTS failed: {exc}") from exc


@app.post("/api/voice/stt")
async def deepgram_stt(request: Request) -> Dict[str, Any]:
    """Transcribe recorded mic audio via Deepgram Nova-3 STT."""
    if not voice_engine.configured:
        raise HTTPException(status_code=503, detail="DEEPGRAM_API_KEY not configured in .env")
    audio_bytes = await request.body()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio payload")
    mime_type = request.headers.get("content-type", "audio/webm").split(";")[0].strip()
    try:
        return voice_engine.transcribe_audio(audio_bytes, mime_type=mime_type)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=exc.code, detail=f"Deepgram STT error: {err_body}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Deepgram STT failed: {exc}") from exc
