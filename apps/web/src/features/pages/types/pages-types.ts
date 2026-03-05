export interface PagePublic {
  id: string;
  title: string;
  description: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface PageDetailPublic extends PagePublic {
  htmlContent: string;
}

export interface PageCreatePayload {
  title: string;
  description?: string;
}

export interface PageUpdatePayload {
  title: string;
}

export interface PageEditPayload {
  instruction: string;
}

export type PageEditStreamEvent =
  | { type: "token"; value: string }
  | { type: "done" }
  | { type: "error"; message: string };
