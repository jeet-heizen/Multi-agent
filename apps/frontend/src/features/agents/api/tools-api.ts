import { apiFetch } from "@/lib/api";

import type { BuiltinTool } from "../types/tools-types";

export async function listBuiltinTools(): Promise<BuiltinTool[]> {
  return apiFetch<BuiltinTool[]>("/tools", { method: "GET" });
}

