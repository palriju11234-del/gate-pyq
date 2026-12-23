import { supabase } from "./supabase";
import type {
  AbandonSessionResponse,
  ActiveSessionResponse,
  CatalogResponse,
  CompleteSessionResponse,
  GenerateSessionRequest,
  GenerateSessionResponse,
  PracticeAnswerResponse,
  PracticePreviewRequest,
  PracticePreviewResponse,
  ProgressHistoryResponse,
  ProgressSummaryResponse,
  SubmitAnswerRequest,
  SubmitAnswerResponse,
  TestAnswerResponse,
} from "../types/api";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === "object" && payload !== null && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0];
      if (typeof first === "object" && first !== null && "msg" in first) {
        const msg = (first as { msg: unknown }).msg;
        if (typeof msg === "string" && msg.trim()) {
          return msg;
        }
      }
    }
  }
  return fallback;
}

async function handleUnauthorized(): Promise<void> {
  try {
    await supabase.auth.signOut();
  } catch {
    // Ignore sign-out errors during forced redirect.
  }
  if (window.location.pathname !== "/login") {
    window.location.replace("/login");
  }
}

async function apiRequest<TResponse>(
  path: string,
  options: RequestInit = {}
): Promise<TResponse> {
  const {
    data: { session },
  } = await supabase.auth.getSession();

  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (session?.access_token) {
    headers.set("Authorization", `Bearer ${session.access_token}`);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      "Could not reach the backend API. Confirm FastAPI is running and CORS is enabled.",
      0
    );
  }

  if (response.status === 401) {
    await handleUnauthorized();
    throw new ApiError("Your session has expired. Please sign in again.", 401);
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errorBody: unknown = await response.json();
      message = extractErrorMessage(errorBody, message);
    } catch {
      // Response body was not JSON.
    }
    throw new ApiError(message, response.status);
  }

  return (await response.json()) as TResponse;
}

export const api = {
  getCatalog(): Promise<CatalogResponse> {
    return apiRequest<CatalogResponse>("/api/catalog");
  },

  previewPractice(body: PracticePreviewRequest): Promise<PracticePreviewResponse> {
    return apiRequest<PracticePreviewResponse>("/api/practice/preview", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  generateSession(body: GenerateSessionRequest): Promise<GenerateSessionResponse> {
    return apiRequest<GenerateSessionResponse>("/api/sessions/generate", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  getSession(sessionId: string): Promise<ActiveSessionResponse> {
    return apiRequest<ActiveSessionResponse>(`/api/sessions/${encodeURIComponent(sessionId)}`);
  },

  submitAnswer(
    sessionId: string,
    body: SubmitAnswerRequest
  ): Promise<SubmitAnswerResponse> {
    return apiRequest<PracticeAnswerResponse | TestAnswerResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/answer`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );
  },

  completeSession(sessionId: string): Promise<CompleteSessionResponse> {
    return apiRequest<CompleteSessionResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/complete`,
      {
        method: "POST",
      }
    );
  },

  abandonSession(sessionId: string): Promise<AbandonSessionResponse> {
    return apiRequest<AbandonSessionResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/abandon`,
      {
        method: "POST",
      }
    );
  },

  getProgressSummary(): Promise<ProgressSummaryResponse> {
    return apiRequest<ProgressSummaryResponse>("/api/progress/summary");
  },

  getProgressHistory(limit = 20, offset = 0): Promise<ProgressHistoryResponse> {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    return apiRequest<ProgressHistoryResponse>(`/api/progress/history?${params.toString()}`);
  },
};
