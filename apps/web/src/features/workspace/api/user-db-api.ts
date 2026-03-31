import { apiFetch } from "@/lib/api";

// ── Types ────────────────────────────────────────────────────────────────────

export interface DbCollection {
  id: string;
  collectionId: string;
  name: string;
  sourceType: "manual" | "page" | "workflow";
  sourceId: string | null;
  schema: Record<string, unknown>;
  recordCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface DbRecord {
  id: string;
  collectionId: string;
  data: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
}

export interface CollectionCreatePayload {
  collectionId: string;
  name: string;
  sourceType?: "manual" | "page" | "workflow";
  sourceId?: string;
  schema?: Record<string, unknown>;
}

export interface CollectionUpdatePayload {
  name?: string;
  schema?: Record<string, unknown>;
}

export interface RecordUpsertPayload {
  data: Record<string, unknown>;
}

// ── Collections ──────────────────────────────────────────────────────────────

export async function listCollections(): Promise<DbCollection[]> {
  return apiFetch<DbCollection[]>("/user-db/collections");
}

export async function createCollection(
  payload: CollectionCreatePayload,
): Promise<DbCollection> {
  return apiFetch<DbCollection>("/user-db/collections", {
    method: "POST",
    body: payload,
  });
}

export async function getCollection(collectionId: string): Promise<DbCollection> {
  return apiFetch<DbCollection>(`/user-db/collections/${collectionId}`);
}

export async function updateCollection(
  collectionId: string,
  payload: CollectionUpdatePayload,
): Promise<DbCollection> {
  return apiFetch<DbCollection>(`/user-db/collections/${collectionId}`, {
    method: "PATCH",
    body: payload,
  });
}

export async function deleteCollection(collectionId: string): Promise<void> {
  await apiFetch<void>(`/user-db/collections/${collectionId}`, {
    method: "DELETE",
  });
}

// ── Records ──────────────────────────────────────────────────────────────────

export async function listRecords(
  collectionId: string,
  skip = 0,
  limit = 100,
): Promise<DbRecord[]> {
  return apiFetch<DbRecord[]>(
    `/user-db/collections/${collectionId}/records?skip=${skip}&limit=${limit}`,
  );
}

export async function createRecord(
  collectionId: string,
  payload: RecordUpsertPayload,
): Promise<DbRecord> {
  return apiFetch<DbRecord>(`/user-db/collections/${collectionId}/records`, {
    method: "POST",
    body: payload,
  });
}

export async function updateRecord(
  collectionId: string,
  recordId: string,
  payload: RecordUpsertPayload,
): Promise<DbRecord> {
  return apiFetch<DbRecord>(
    `/user-db/collections/${collectionId}/records/${recordId}`,
    { method: "PATCH", body: payload },
  );
}

export async function deleteRecord(
  collectionId: string,
  recordId: string,
): Promise<void> {
  await apiFetch<void>(
    `/user-db/collections/${collectionId}/records/${recordId}`,
    { method: "DELETE" },
  );
}
