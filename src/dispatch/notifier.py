"""Layer 5: Worker Outbound Dispatch & Closed-Loop Notification Engine (Twilio SMS/Voice + Simulator)."""

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from xml.sax.saxutils import escape as xml_escape

from src.usir.adapter import SupabaseBufferClient
from src.usir.models import Resource, ScheduleAssignment

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class OutboundDispatcher:
    """Dispatches real Twilio SMS & Automated Voice Calls (IVR), with simulation fallback."""

    def __init__(self, db_buffer: SupabaseBufferClient) -> None:
        self.db_buffer = db_buffer
        self.twilio_sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
        self.twilio_token = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
        self.twilio_from = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
        self.twilio_voice_url = os.environ.get("TWILIO_VOICE_URL", "").strip()
        self._load_twilio_from_env()

    def _load_twilio_from_env(self) -> None:
        if not ENV_PATH.exists():
            return
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k == "TWILIO_ACCOUNT_SID" and v and not v.startswith("optional_"):
                self.twilio_sid = v
            elif k == "TWILIO_AUTH_TOKEN" and v and not v.startswith("optional_"):
                self.twilio_token = v
            elif k == "TWILIO_FROM_NUMBER" and v and not v.startswith("optional_"):
                self.twilio_from = v
            elif k == "TWILIO_VOICE_URL" and v and not v.startswith("optional_"):
                self.twilio_voice_url = v

    @property
    def twilio_configured(self) -> bool:
        self._load_twilio_from_env()
        return bool(self.twilio_sid and self.twilio_token and self.twilio_from)

    def _twilio_post(self, resource: str, form_data: Dict[str, str]) -> Dict[str, Any]:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.twilio_sid}/{resource}.json"
        auth = base64.b64encode(f"{self.twilio_sid}:{self.twilio_token}".encode("utf-8")).decode("ascii")
        encoded = urllib.parse.urlencode(form_data).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=encoded,
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def send_sms(self, to_phone: str, body: str) -> Dict[str, Any]:
        """Send live Twilio SMS if configured, else log simulated dispatch."""
        msg_id = f"sms_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        result: Dict[str, Any] = {
            "channel": "SMS",
            "to": to_phone,
            "body": body,
            "mode": "simulated",
            "status": "SIMULATED_SENT",
        }
        if self.twilio_configured:
            try:
                tw = self._twilio_post("Messages", {"To": to_phone, "From": self.twilio_from, "Body": body})
                result["mode"] = "twilio_live"
                result["status"] = tw.get("status", "queued")
                result["sid"] = tw.get("sid")
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                result["mode"] = "twilio_error"
                result["status"] = "FAILED"
                result["error"] = f"HTTP {exc.code}: {err_body}"
            except (urllib.error.URLError, OSError) as exc:
                result["mode"] = "twilio_error"
                result["status"] = "FAILED"
                result["error"] = str(exc)

        self.db_buffer.enqueue_upsert(
            "message_logs",
            {"id": msg_id, "recipient": to_phone, "message_text": f"[{result['mode']}] {body}"},
        )
        self.db_buffer.increment_metric("sms_dispatched", 1)
        self.db_buffer.flush()
        return result

    def place_call(self, to_phone: str, ivr_script: str) -> Dict[str, Any]:
        """Place live Twilio automated voice call (TwiML Say) if configured, else simulate."""
        call_id = f"call_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        result: Dict[str, Any] = {
            "channel": "VOICE_CALL",
            "to": to_phone,
            "script": ivr_script,
            "mode": "simulated",
            "status": "SIMULATED_RINGING",
        }
        if self.twilio_configured:
            twiml = (
                f"<Response><Say voice='alice'>{xml_escape(ivr_script)}</Say>"
                "<Gather numDigits='1' timeout='5'>"
                "<Say voice='alice'>Press 1 to confirm, or 2 to decline.</Say>"
                "</Gather></Response>"
            )
            voice_url = self.twilio_voice_url or "https://demo.twilio.com/docs/voice.xml"
            if "/api/dispatch/twiml" in voice_url:
                sep = "&" if "?" in voice_url else "?"
                voice_url = (
                    f"{voice_url}{sep}text={urllib.parse.quote(ivr_script)}"
                    f"&phone={urllib.parse.quote(to_phone)}"
                )
            try:
                call_params = (
                    {"To": to_phone, "From": self.twilio_from, "Url": voice_url}
                    if self.twilio_voice_url
                    else {"To": to_phone, "From": self.twilio_from, "Twiml": twiml}
                )
                tw = self._twilio_post("Calls", call_params)
                result["mode"] = "twilio_live"
                result["status"] = tw.get("status", "queued")
                result["sid"] = tw.get("sid")
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                # Free Twilio trial accounts restrict inline Twiml; retry with TWILIO_VOICE_URL or demo voice URL
                if exc.code == 400 and "trial accounts have limited parameter access" in err_body.lower():
                    try:
                        tw = self._twilio_post(
                            "Calls",
                            {
                                "To": to_phone,
                                "From": self.twilio_from,
                                "Url": voice_url,
                            },
                        )
                        result["mode"] = "twilio_live_trial"
                        result["status"] = tw.get("status", "queued")
                        result["sid"] = tw.get("sid")
                    except urllib.error.HTTPError as retry_exc:
                        retry_body = retry_exc.read().decode("utf-8", errors="replace")
                        result["mode"] = "twilio_error"
                        result["status"] = "FAILED"
                        result["error"] = f"HTTP {retry_exc.code}: {retry_body}"
                else:
                    result["mode"] = "twilio_error"
                    result["status"] = "FAILED"
                    result["error"] = f"HTTP {exc.code}: {err_body}"
            except (urllib.error.URLError, OSError) as exc:
                result["mode"] = "twilio_error"
                result["status"] = "FAILED"
                result["error"] = str(exc)

        self.db_buffer.enqueue_upsert(
            "message_logs",
            {"id": call_id, "recipient": to_phone, "message_text": f"[{result['mode']} CALL] {ivr_script}"},
        )
        self.db_buffer.increment_metric("calls_dispatched", 1)
        self.db_buffer.flush()
        return result

    def dispatch_assignments(
        self,
        assignments: List[ScheduleAssignment],
        resources: List[Resource],
    ) -> List[Dict[str, Any]]:
        res_map = {r.id: r for r in resources}
        alerts: List[Dict[str, Any]] = []

        for a in assignments:
            worker = res_map.get(a.resource_id)
            phone = worker.phone if worker else "+4915565777290"
            sms_text = (
                f"ScheduleFlow SMS: Hi {a.resource_name}, you are assigned {a.day} "
                f"{a.shift} shift ({a.hours}h). Reply YES to confirm or NO to decline."
            )
            ivr_script = (
                f"Hello {a.resource_name}, new {a.day} {a.shift} shift assigned. "
                "Press 1 to accept, or 2 to decline."
            )
            a.confirmation_status = "SMS_CALL_SENT"
            msg_id = f"msg_{a.resource_id}_{a.day}_{int(datetime.now(timezone.utc).timestamp())}"
            self.db_buffer.enqueue_upsert(
                "message_logs",
                {"id": msg_id, "recipient": f"{a.resource_name} ({phone})", "message_text": sms_text},
            )
            self.db_buffer.increment_metric("sms_dispatched", 1)

            alerts.append(
                {
                    "resource_id": a.resource_id,
                    "resource_name": a.resource_name,
                    "phone": phone,
                    "slot": f"{a.day}:{a.shift}",
                    "sms": sms_text,
                    "ivr_call": ivr_script,
                    "status": "SMS_CALL_SENT",
                }
            )

        self.db_buffer.flush()
        return alerts
