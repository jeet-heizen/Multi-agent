export interface SipCredentials {
  extension: string;
  username: string;
  password: string;
  domain: string;
  port: number;
  transport: string;
  websocket_url: string;
  sip_uri: string;
}

export interface InitiateCallPayload {
  call_sid: string;
  user_id: string;
  from: string;
  to: string;
  direction: "outbound" | "inbound";
  phone_number: string;
}

export interface CallEndPayload {
  callSid: string;
  duration: number;
  status: "completed" | "failed" | "no-answer";
  userId: string;
}

export interface CallRecord {
  callSid: string;
  phoneNumber: string;
  duration: number;
  status: string;
  direction: string;
  recordingUrl: string | null;
  recordingSid: string | null;
  transcript: string | null;
  mainTopicsSummary: string | null;
  recruiterSummary: string | null;
  questionsAnswersSummary: string | null;
  createdAt: string;
}

export interface IvrDigitsPayload {
  callSid: string;
  digits: string;
  description?: string;
  timestamp?: string;
}
