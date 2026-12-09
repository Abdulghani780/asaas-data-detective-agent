import { readStreamedAnswer, type LiveReply } from '../asaas-ui/assistant/stream';

export interface VerificationResult {
  verified: boolean;
  mutation_confirmed: boolean;
  diff_summary?: string | null;
  evidence_tool: string;
  error?: string | null;
}

export interface ChartSpec {
  success: boolean;
  chart_type: string;
  x_column?: string | null;
  y_column?: string | null;
  labels: string[];
  values: number[];
}

export interface AgentResponse {
  reply: string;
  tool_used: string;
  verification: VerificationResult;
  table_preview: Record<string, unknown>[];
  chart_spec?: ChartSpec | null;
  recommendations: string[];
  can_undo: boolean;
  download_links: Record<string, string>;
  dataset_rows: number | null;
  proposal: CleanProposal | null;
}

export interface CleanProposal {
  id: string;
  title: string;
  description: string;
}

export interface UploadResponse {
  session_id: string;
  dataset_name: string;
  rows: number;
  columns: number;
  column_names: string[];
  table_preview: Record<string, unknown>[];
}

export interface UndoResponse {
  success: boolean;
  message: string;
  rows_restored: number;
  table_preview: Record<string, unknown>[];
}

export interface LLMStatus {
  connected: boolean;
  base_url: string;
  active_model: string;
  models: string[];
}

async function parseJson<T>(res: Response): Promise<T> {
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const message = data?.message ?? data?.detail;
    throw new Error(typeof message === 'string' ? message : 'تعذّر إكمال الطلب. أعد المحاولة.');
  }
  if (!data) throw new Error('أعاد الخادم استجابة غير قابلة للقراءة');
  return data as T;
}

export async function createSession(userId = 'asaas_user'): Promise<{ id: string }> {
  const res = await fetch('/api/v1/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user_id: userId }),
  });
  return parseJson<{ id: string }>(res);
}

export async function uploadDataset(sessionId: string, file: File): Promise<UploadResponse> {
  const fd = new FormData();
  fd.append('file', file);
  const res = await fetch(`/api/v1/sessions/${sessionId}/upload`, {
    method: 'POST',
    body: fd,
  });
  return parseJson<UploadResponse>(res);
}

export async function chatWithAgent(sessionId: string, message: string, onProgress: (reply: LiveReply) => void): Promise<AgentResponse> {
  const response = await readStreamedAnswer(fetch(`/api/v1/sessions/${sessionId}/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  }), onProgress);
  const attachment = response.attachments?.find((item) => typeof item === 'object' && item !== null &&
    'type' in item && item.type === 'analysis_result' && 'result' in item);
  if (!attachment || typeof attachment !== 'object' || !('result' in attachment)) {
    throw new Error('لم تكتمل نتيجة التحليل. حاول مرة أخرى.');
  }
  return attachment.result as AgentResponse;
}

export async function confirmClean(sessionId: string, proposalId: string): Promise<AgentResponse> {
  const res = await fetch(`/api/v1/sessions/${sessionId}/clean/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ proposal_id: proposalId }),
  });
  return parseJson<AgentResponse>(res);
}

export async function undoLastChange(sessionId: string): Promise<UndoResponse> {
  const res = await fetch(`/api/v1/sessions/${sessionId}/undo`, {
    method: 'POST',
  });
  return parseJson<UndoResponse>(res);
}

export function getExportUrl(sessionId: string, fmt: 'csv' | 'excel' | 'pdf'): string {
  return `/api/v1/sessions/${sessionId}/export/${fmt}`;
}

export async function getLlmStatus(): Promise<LLMStatus> {
  const res = await fetch('/api/v1/llm/status');
  return parseJson<LLMStatus>(res);
}

export async function connectLlm(baseUrl: string, apiKey: string, preferredModel?: string): Promise<LLMStatus> {
  const res = await fetch('/api/v1/llm/connect', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      base_url: baseUrl,
      api_key: apiKey,
      preferred_model: preferredModel || null,
    }),
  });
  return parseJson<LLMStatus>(res);
}

export async function selectLlmModel(modelName: string): Promise<LLMStatus> {
  const res = await fetch('/api/v1/llm/select-model', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model_name: modelName }),
  });
  return parseJson<LLMStatus>(res);
}

