"""Self-hosted calling pipeline.

Flow:
  1. Frontend POSTs call-end  →  this backend
  2. We wait 3 s then ask the VoIP API to upload {callSid}.wav → S3
  3. Download the WAV from S3 and stream it through Whisper for a diarized transcript
  4. Generate main-topics / summary / Q&A via LLM
  5. Save everything to CallRecord in MongoDB
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx

from app.db.client import prisma
from app.core.settings import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# In-memory IVR digit store  (keyed by callSid, cleared after use)
# ---------------------------------------------------------------------------

_ivr_store: dict[str, list[dict[str, str]]] = {}


def store_ivr_digits(
    call_sid: str,
    digits: str,
    description: str = "",
    timestamp: str = "",
) -> None:
    _ivr_store.setdefault(call_sid, []).append(
        {"digits": digits, "description": description, "timestamp": timestamp}
    )


def pop_ivr_digits(call_sid: str) -> list[dict[str, str]]:
    return _ivr_store.pop(call_sid, [])


# ---------------------------------------------------------------------------
# VoIP API: ask it to upload the recording to S3
# ---------------------------------------------------------------------------


async def trigger_recording_upload(
    *,
    call_sid: str,
    duration: int,
    status: str,
    user_id: str,
) -> dict[str, Any]:
    voip_url = settings.VOIP_API_URL.rstrip("/")
    async with httpx.AsyncClient(timeout=90) as client:
        resp = await client.post(
            f"{voip_url}/api/v1/recordings/upload-by-callsid",
            json={
                "call_sid": call_sid,
                "duration": duration,
                "status": status,
                "user_id": user_id,
            },
        )
    resp.raise_for_status()
    body = resp.json()
    # Handle both { data: {...} } and flat response shapes
    return body.get("data", body)


# ---------------------------------------------------------------------------
# Whisper: stream-transcribe from a WAV URL
# ---------------------------------------------------------------------------


async def _download_wav(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.get(url, follow_redirects=True)
    if resp.status_code >= 400:
        raise ValueError(f"Failed to download recording ({resp.status_code}): {url}")
    return resp.content


def _format_transcript(segments: list[dict[str, Any]]) -> str:
    """Convert a list of diarized segments into a readable markdown transcript."""
    lines: list[str] = []
    current_speaker: str | None = None
    buffer: list[str] = []

    for seg in segments:
        speaker = seg.get("speaker") or "Speaker"
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        if speaker != current_speaker:
            if buffer and current_speaker:
                lines.append(f"**{current_speaker}:** {' '.join(buffer)}")
            current_speaker = speaker
            buffer = [text]
        else:
            buffer.append(text)

    if buffer and current_speaker:
        lines.append(f"**{current_speaker}:** {' '.join(buffer)}")

    return "\n\n".join(lines)


async def transcribe_from_url(recording_url: str) -> str:
    """Download WAV from S3 and stream through Whisper; return markdown transcript."""
    whisper_url = settings.WHISPER_STREAM_URL.rstrip("/")
    wav_bytes = await _download_wav(recording_url)

    segments: list[dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=600) as client:
        async with client.stream(
            "POST",
            whisper_url,
            files={"file": ("recording.wav", wav_bytes, "audio/wav")},
            params={"speakers": "true", "language": "en"},
        ) as resp:
            if resp.status_code >= 400:
                raise ValueError(
                    f"Whisper API error {resp.status_code}: {await resp.aread()!r}"
                )

            # Parse SSE stream
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                try:
                    event_data = json.loads(raw)
                    if isinstance(event_data, dict) and "text" in event_data:
                        segments.append(event_data)
                except json.JSONDecodeError:
                    pass

    return _format_transcript(segments)


# ---------------------------------------------------------------------------
# LLM summarization
# ---------------------------------------------------------------------------


_SUMMARY_PROMPT = """\
You are a call analyst. Analyze the phone call transcript below and return ONLY a valid JSON object (no markdown fences) with exactly these three keys:

- "mainTopicsSummary": a markdown bullet-point list of the main topics discussed
- "recruiterSummary": a concise 2-4 sentence narrative summary of the call
- "questionsAnswersSummary": a markdown list of questions asked during the call and their answers (write "No answer" if a question went unanswered)

Transcript:
{transcript}
"""


async def generate_call_summaries(
    transcript: str,
    user_id: str | None,
) -> dict[str, str]:
    blank: dict[str, str] = {
        "mainTopicsSummary": "",
        "recruiterSummary": "",
        "questionsAnswersSummary": "",
    }
    if not transcript.strip():
        return blank

    from app.llm.langgraph.model import build_chat_model, ModelConfig, KEY_NAME_FOR_PROVIDER
    from app.services.secrets_service import get_secret

    model_config: ModelConfig | None = None
    if user_id:
        agent = await prisma.agent.find_first(
            where={"userId": user_id, "kind": "sub", "name": "Meeting Summarizer"}
        )
        if agent and agent.provider and agent.model:
            secret_key = KEY_NAME_FOR_PROVIDER.get(agent.provider)
            if secret_key:
                api_key = await get_secret(user_id=user_id, key=secret_key)
                if api_key:
                    model_config = ModelConfig(
                        provider=agent.provider,
                        model=agent.model,
                        api_key=api_key,
                    )

    model = build_chat_model(streaming=False, config=model_config)
    response = await model.ainvoke(_SUMMARY_PROMPT.format(transcript=transcript))
    content: str = getattr(response, "content", "") or ""

    try:
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("not a dict")
        return {
            "mainTopicsSummary": str(parsed.get("mainTopicsSummary", "")),
            "recruiterSummary": str(parsed.get("recruiterSummary", "")),
            "questionsAnswersSummary": str(parsed.get("questionsAnswersSummary", "")),
        }
    except Exception:
        return {**blank, "recruiterSummary": content}


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------


async def upsert_call_record(
    *,
    call_sid: str,
    user_id: str | None = None,
    phone_number: str | None = None,
    from_number: str | None = None,
    direction: str = "outbound",
    duration: int = 0,
    status: str = "completed",
    recording_url: str | None = None,
    recording_key: str | None = None,
) -> Any:
    existing = await prisma.callrecord.find_first(where={"callSid": call_sid})
    data: dict[str, Any] = {
        "direction": direction,
        "duration": duration,
        "status": status,
    }
    if user_id is not None:
        data["userId"] = user_id
    if phone_number is not None:
        data["phoneNumber"] = phone_number
    if from_number is not None:
        data["fromNumber"] = from_number
    if recording_url is not None:
        data["recordingUrl"] = recording_url
    if recording_key is not None:
        data["recordingKey"] = recording_key

    if existing:
        return await prisma.callrecord.update(where={"id": existing.id}, data=data)
    return await prisma.callrecord.create(data={"callSid": call_sid, **data})


async def _save_transcript_and_summaries(
    call_sid: str,
    transcript: str,
    summaries: dict[str, str],
) -> None:
    record = await prisma.callrecord.find_first(where={"callSid": call_sid})
    if not record:
        return
    await prisma.callrecord.update(
        where={"id": record.id},
        data={
            "transcript": transcript or None,
            "mainTopicsSummary": summaries.get("mainTopicsSummary") or None,
            "recruiterSummary": summaries.get("recruiterSummary") or None,
            "questionsAnswersSummary": summaries.get("questionsAnswersSummary") or None,
        },
    )


# ---------------------------------------------------------------------------
# Pipeline entry-points
# ---------------------------------------------------------------------------


async def process_call_end(
    *,
    call_sid: str,
    duration: int,
    status: str,
    user_id: str | None,
) -> None:
    """Full async pipeline triggered on hangup from the frontend."""
    # Give Asterisk a moment to finish writing the WAV
    await asyncio.sleep(3)

    # Ensure a minimal record exists even if the upload fails
    await upsert_call_record(
        call_sid=call_sid,
        user_id=user_id,
        duration=duration,
        status=status,
    )

    # Ask VoIP API to upload {callSid}.wav → S3
    try:
        upload_result = await trigger_recording_upload(
            call_sid=call_sid,
            duration=duration,
            status=status,
            user_id=user_id or "",
        )
    except Exception as exc:
        logger.error("Recording upload failed for %s: %s", call_sid, exc)
        return

    s3_url: str = upload_result.get("s3_url") or ""
    s3_key: str = upload_result.get("s3_key") or ""

    # Pull phone numbers out of metadata / callback_payload
    metadata: dict = upload_result.get("metadata") or {}
    callback: dict = upload_result.get("callback_payload") or {}
    phone_number = (
        metadata.get("phone_number")
        or metadata.get("to")
        or callback.get("to")
        or ""
    )
    from_number = metadata.get("from") or callback.get("from") or ""

    await upsert_call_record(
        call_sid=call_sid,
        user_id=user_id,
        phone_number=phone_number or None,
        from_number=from_number or None,
        duration=duration,
        status=status,
        recording_url=s3_url or None,
        recording_key=s3_key or None,
    )

    if not s3_url:
        logger.warning("No S3 URL for %s; skipping transcription", call_sid)
        return

    await _run_transcription_and_summary(
        call_sid=call_sid, recording_url=s3_url, user_id=user_id
    )


async def process_recording_callback(
    *,
    call_sid: str,
    recording_url: str,
    recording_key: str,
    duration: int,
    from_number: str,
    to_number: str,
    direction: str,
    user_id: str | None,
) -> None:
    """Pipeline for callback-style flow (VoIP system calls us directly)."""
    await upsert_call_record(
        call_sid=call_sid,
        user_id=user_id,
        phone_number=to_number or None,
        from_number=from_number or None,
        direction=direction,
        duration=duration,
        status="completed",
        recording_url=recording_url,
        recording_key=recording_key,
    )
    await _run_transcription_and_summary(
        call_sid=call_sid, recording_url=recording_url, user_id=user_id
    )


async def _run_transcription_and_summary(
    *, call_sid: str, recording_url: str, user_id: str | None
) -> None:
    ivr_digits = pop_ivr_digits(call_sid)

    transcript = ""
    try:
        transcript = await transcribe_from_url(recording_url)
        if ivr_digits and transcript:
            ivr_text = "**IVR:** " + " > ".join(
                f"{d['description']} ({d['digits']})"
                if d.get("description")
                else d["digits"]
                for d in ivr_digits
            )
            transcript = ivr_text + "\n\n" + transcript
    except Exception as exc:
        logger.error("Transcription failed for %s: %s", call_sid, exc)

    summaries: dict[str, str] = {}
    if transcript:
        try:
            summaries = await generate_call_summaries(transcript, user_id)
        except Exception as exc:
            logger.error("Summary generation failed for %s: %s", call_sid, exc)

    await _save_transcript_and_summaries(call_sid, transcript, summaries)
    logger.info("Call pipeline complete for %s", call_sid)


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


async def get_call_history(user_id: str) -> list[Any]:
    return await prisma.callrecord.find_many(
        where={"userId": user_id},
        order={"createdAt": "desc"},
    )
