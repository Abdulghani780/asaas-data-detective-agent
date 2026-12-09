import { type FormEvent, type RefObject, useEffect, useRef, useState } from 'react';
import type { LiveReply } from '../asaas-ui/assistant/stream';
import {
  type AgentResponse,
  type ChartSpec,
  type CleanProposal,
  type LLMStatus,
  type UploadResponse,
  chatWithAgent,
  confirmClean,
  connectLlm,
  createSession,
  getLlmStatus,
  selectLlmModel,
  undoLastChange,
  uploadDataset,
} from './api';
import { t, type ArKey } from '../content';

export type PendingAction = 'upload' | 'chat' | 'clean' | 'undo' | null;

export interface Message {
  id: number;
  role: 'user' | 'agent';
  text: string;
  evidence?: string;
  verified?: boolean;
}

export function errorMessage(error: unknown): string {
  if (error instanceof TypeError) return t('error.network');
  return error instanceof Error ? error.message : t('error.generic');
}

/** Quick-prompt actions shown in the tools grid. */
export const ACTIONS: { labelKey: ArKey; promptKey: ArKey; icon: 'grid' | 'checkCircle' | 'edit' | 'trend' }[] = [
  { labelKey: 'tools.explore', promptKey: 'action.explore', icon: 'grid' },
  { labelKey: 'tools.quality', promptKey: 'action.quality', icon: 'checkCircle' },
  { labelKey: 'tools.clean', promptKey: 'action.clean', icon: 'edit' },
  { labelKey: 'tools.chart', promptKey: 'action.chart', icon: 'trend' },
];

export const EXPORTS = [
  { format: 'csv', labelKey: 'exports.csv' },
  { format: 'excel', labelKey: 'exports.excel' },
  { format: 'pdf', labelKey: 'exports.pdf' },
] as const;

export interface ProviderPreset {
  id: string;
  url: string;
  /** Fixed label, or a dictionary key for translated presets. */
  label?: string;
  labelKey?: ArKey;
}

export const PROVIDERS: ProviderPreset[] = [
  { id: 'openai', label: 'OpenAI', url: 'https://api.openai.com/v1' },
  { id: 'openrouter', label: 'OpenRouter', url: 'https://openrouter.ai/api/v1' },
  { id: 'groq', label: 'Groq', url: 'https://api.groq.com/openai/v1' },
  { id: 'together', label: 'Together AI', url: 'https://api.together.xyz/v1' },
  { id: 'ollama', label: 'Ollama', url: 'http://127.0.0.1:11434/v1' },
  { id: 'custom', labelKey: 'provider.custom', url: '' },
];

export const TOOL_NAMES: Record<string, ArKey> = {
  explore_data: 'tool.explore_data',
  check_quality: 'tool.check_quality',
  clean_data: 'tool.clean_data',
  propose_clean: 'tool.propose_clean',
  generate_chart_spec: 'tool.generate_chart_spec',
  summarize_numeric: 'tool.summarize_numeric',
  sandbox_python: 'tool.sandbox_python',
};

export interface Workspace {
  // dataset / session
  sessionId: string | null;
  file: File | null;
  setFile: (file: File | null) => void;
  dataset: UploadResponse | null;
  pending: PendingAction;
  uploadError: string;
  actionError: string;
  // chat
  messages: Message[];
  draft: string;
  setDraft: (value: string) => void;
  canUndo: boolean;
  chart: ChartSpec | null;
  view: 'table' | 'chart';
  setView: (view: 'table' | 'chart') => void;
  liveReply: LiveReply | null;
  logRef: RefObject<HTMLDivElement | null>;
  // clean proposal
  proposal: CleanProposal | null;
  setProposal: (proposal: CleanProposal | null) => void;
  proposalError: string;
  // llm provider
  provider: LLMStatus | null;
  providerBusy: boolean;
  providerError: string;
  preset: string;
  setPreset: (value: string) => void;
  baseUrl: string;
  setBaseUrl: (value: string) => void;
  apiKey: string;
  setApiKey: (value: string) => void;
  providerConnected: boolean;
  // actions
  handleUpload: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  sendPrompt: (value: string) => Promise<void>;
  handleConfirmClean: () => Promise<void>;
  handleUndo: () => Promise<void>;
  handleConnect: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  handleSelectModel: (model: string) => Promise<void>;
  /** Clears field-level server errors when the user edits the related input. */
  clearErrors: (scope: 'upload' | 'provider') => void;
}

/**
 * All workspace state and actions for the single-screen Data Detective app.
 * Pages and panels share this one hook result instead of prop-drilling
 * a dozen pieces of state.
 */
export function useWorkspace(): Workspace {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dataset, setDataset] = useState<UploadResponse | null>(null);
  const [pending, setPending] = useState<PendingAction>(null);
  const [uploadError, setUploadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [canUndo, setCanUndo] = useState(false);
  const [chart, setChart] = useState<ChartSpec | null>(null);
  const [view, setView] = useState<'table' | 'chart'>('table');
  const [proposal, setProposal] = useState<CleanProposal | null>(null);
  const [proposalError, setProposalError] = useState('');
  const [liveReply, setLiveReply] = useState<LiveReply | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const nextMessage = useRef(0);

  const [provider, setProvider] = useState<LLMStatus | null>(null);
  const [preset, setPreset] = useState('openrouter');
  const [baseUrl, setBaseUrl] = useState('https://openrouter.ai/api/v1');
  const [apiKey, setApiKey] = useState('');
  const [providerBusy, setProviderBusy] = useState(false);
  const [providerError, setProviderError] = useState('');

  useEffect(() => {
    let active = true;
    getLlmStatus().then((status) => {
      if (!active) return;
      setProvider(status);
      setBaseUrl(status.base_url);
      setPreset(PROVIDERS.find(({ url }) => url === status.base_url)?.id ?? 'custom');
    }).catch((error: unknown) => {
      if (active) setProviderError(errorMessage(error));
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const thread = logRef.current;
    if (thread) thread.scrollTop = thread.scrollHeight;
  }, [messages, pending, liveReply]);

  function addMessage(message: Omit<Message, 'id'>) {
    const id = nextMessage.current++;
    setMessages((current) => [...current, { ...message, id }]);
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file || pending) return;
    setUploadError('');
    setActionError('');
    setPending('upload');
    try {
      const id = sessionId ?? (await createSession()).id;
      setSessionId(id);
      const result = await uploadDataset(id, file);
      setDataset(result);
      setMessages([]);
      setChart(null);
      setView('table');
      setCanUndo(false);
    } catch (error) {
      setUploadError(errorMessage(error));
    } finally {
      setPending(null);
    }
  }

  function applyResult(result: AgentResponse) {
    setCanUndo(result.can_undo);
    if (result.proposal) {
      setProposalError('');
      setProposal(result.proposal);
    }
    if (result.verification.mutation_confirmed && result.dataset_rows !== null) {
      setDataset((current) => current && {
        ...current, rows: result.dataset_rows ?? current.rows, table_preview: result.table_preview,
      });
      setChart(null);
      setView('table');
    } else if (result.tool_used === 'explore_data' && result.verification.verified) {
      setDataset((current) => current && { ...current, table_preview: result.table_preview });
      setView('table');
    }
    if (result.chart_spec?.success && result.chart_spec.labels.length) {
      setChart(result.chart_spec);
      setView('chart');
    }
    const toolKey = TOOL_NAMES[result.verification.evidence_tool];
    addMessage({
      role: 'agent',
      text: [result.reply, ...result.recommendations].join('\n'),
      evidence: toolKey ? t(toolKey) : (result.verification.error ? t('chat.failedEvidence') : undefined),
      verified: result.proposal ? undefined : result.verification.verified,
    });
  }

  async function sendPrompt(value: string) {
    const text = value.trim();
    if (!sessionId || !dataset || !text || pending) return;
    setActionError('');
    addMessage({ role: 'user', text });
    setPending('chat');
    try {
      applyResult(await chatWithAgent(sessionId, text, setLiveReply));
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setLiveReply(null);
      setPending(null);
    }
  }

  async function handleConfirmClean() {
    if (!sessionId || !proposal || pending) return;
    setProposalError('');
    setPending('clean');
    try {
      applyResult(await confirmClean(sessionId, proposal.id));
      setProposal(null);
    } catch (error) {
      setProposalError(errorMessage(error));
    } finally {
      setPending(null);
    }
  }

  async function handleUndo() {
    if (!sessionId || !canUndo || pending) return;
    setActionError('');
    setPending('undo');
    try {
      const result = await undoLastChange(sessionId);
      setCanUndo(false);
      setChart(null);
      setView('table');
      setDataset((current) => current && {
        ...current, rows: result.rows_restored, table_preview: result.table_preview,
      });
      addMessage({ role: 'agent', text: result.message, evidence: t('chat.undoEvidence'), verified: true });
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setPending(null);
    }
  }

  async function handleConnect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!baseUrl.trim() || providerBusy) return;
    setProviderError('');
    setProviderBusy(true);
    try {
      const status = await connectLlm(baseUrl.trim(), apiKey.trim(), provider?.active_model);
      setProvider(status);
      setApiKey('');
    } catch (error) {
      setProviderError(errorMessage(error));
    } finally {
      setProviderBusy(false);
    }
  }

  async function handleSelectModel(model: string) {
    setProviderError('');
    setProviderBusy(true);
    try {
      setProvider(await selectLlmModel(model));
    } catch (error) {
      setProviderError(errorMessage(error));
    } finally {
      setProviderBusy(false);
    }
  }

  function clearErrors(scope: 'upload' | 'provider') {
    if (scope === 'upload') setUploadError('');
    else setProviderError('');
  }

  return {
    sessionId, file, setFile, dataset, pending, uploadError, actionError,
    messages, draft, setDraft, canUndo, chart, view, setView, liveReply, logRef,
    proposal, setProposal, proposalError,
    provider, providerBusy, providerError, preset, setPreset, baseUrl, setBaseUrl,
    apiKey, setApiKey,
    providerConnected: Boolean(provider?.connected),
    handleUpload, sendPrompt, handleConfirmClean, handleUndo,
    handleConnect, handleSelectModel, clearErrors,
  };
}
