import { getAccessToken } from "@/features/auth/utils/token-storage";
import { runtimeEnv } from "@/lib/runtime-env";

export class ApiError extends Error {
  public readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export type ApiFetchOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
  auth?: boolean;
};

function getApiBaseUrl(): string {
  return runtimeEnv("NEXT_PUBLIC_API_URL", "http://localhost:8001");
}

export async function apiFetch<TResponse>(
  path: string,
  options: ApiFetchOptions = {},
): Promise<TResponse> {
  const url = `${getApiBaseUrl()}${path}`;

  const headers = new Headers(options.headers);
  headers.set("content-type", "application/json");

  if (options.auth !== false) {
    const token = getAccessToken();
    if (token) {
      headers.set("authorization", `Bearer ${token}`);
    }
  }

  const res = await fetch(url, {
    ...options,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    cache: "no-store",
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new ApiError(text || res.statusText, res.status);
  }

  if (res.status === 204) {
    return undefined as unknown as TResponse;
  }

  return (await res.json()) as TResponse;
}

