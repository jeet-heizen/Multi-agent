import { apiFetch } from "@/lib/api";
import { runtimeEnv } from "@/lib/runtime-env";
import type {
  CallEndPayload,
  CallRecord,
  IvrDigitsPayload,
  InitiateCallPayload,
  SipCredentials,
} from "../types/phone-types";

// ── VoIP Flask API (SIP credentials + call metadata) ─────────────────
// These two calls go directly to the self-hosted VoIP API, not our backend,
// because they need to happen before/during the SIP session.

function voipUrl(): string {
  return runtimeEnv("NEXT_PUBLIC_VOIP_API_URL", "https://voip.pags.ai").replace(/\/$/, "");
}

export async function getSipCredentials(extension = "1000"): Promise<SipCredentials> {
  const res = await fetch(`${voipUrl()}/api/v1/sip/credentials?extension=${extension}`, {
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`SIP credentials failed: ${res.statusText}`);
  const json = await res.json();
  return (json.data ?? json) as SipCredentials;
}

export async function initiateCall(payload: InitiateCallPayload): Promise<void> {
  const res = await fetch(`${voipUrl()}/api/v1/calls/initiate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Initiate call failed: ${res.statusText}`);
}

// ── Our Python backend (/phone/...) ───────────────────────────────────
// call-end is public (no auth token needed)
// history requires auth (apiFetch adds Bearer token automatically)

export function notifyCallEnd(payload: CallEndPayload): Promise<{ status: string }> {
  return apiFetch<{ status: string }>("/phone/selfhosted/call-end", {
    method: "POST",
    auth: false,
    body: payload,
  });
}

export function notifyIvrDigits(payload: IvrDigitsPayload): Promise<{ status: string }> {
  return apiFetch<{ status: string }>("/phone/selfhosted/ivr", {
    method: "POST",
    auth: false,
    body: payload,
  });
}

export async function getCallHistory(): Promise<CallRecord[]> {
  const res = await apiFetch<{ success: boolean; history: CallRecord[] }>("/phone/history");
  return res.history ?? [];
}
