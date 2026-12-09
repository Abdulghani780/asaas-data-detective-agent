import type { FormEvent, ReactNode } from 'react';
import { Icon } from '../asaas-ui/ui/Icon';
import { Button } from '../asaas-ui/ui/Button';
import { Glass } from '../asaas-ui/ui/Glass';
import { PasswordInput } from '../asaas-ui/ui/PasswordInput';
import { Select, TextInput } from '../asaas-ui/ui/Field';
import { formatNumber } from '../asaas-ui/lib/format';
import { t } from '../content';
import { getExportUrl } from '../lib/api';
import { ACTIONS, EXPORTS, PROVIDERS, type ProviderPreset, type Workspace } from '../lib/workspace';

interface DatasetPanelProps {
  ws: Workspace;
}

function providerLabel(provider: ProviderPreset): string {
  return provider.label ?? (provider.labelKey ? t(provider.labelKey) : provider.id);
}

/** Left column: file upload, quick tools, undo, exports and LLM provider settings. */
export function DatasetPanel({ ws }: DatasetPanelProps) {
  const {
    file, setFile, dataset, pending, uploadError, sessionId,
    canUndo, provider, providerBusy, providerError, preset, setPreset,
    baseUrl, setBaseUrl, apiKey, setApiKey, providerConnected,
    handleUpload, sendPrompt, handleUndo, handleConnect, handleSelectModel,
    clearErrors,
  } = ws;

  const providerStatus: ReactNode = providerConnected && provider
    ? <>{t('provider.connectedWith')} <bdi>{provider.active_model}</bdi></>
    : t('provider.localNote');

  return (
    <Glass as="aside" thick className="dataset-panel" aria-label={t('file.title')}>
      <section aria-labelledby="file-heading">
        <h2 id="file-heading" className="t-h3">{t('file.title')}</h2>
        <form className="form" onSubmit={handleUpload} aria-busy={pending === 'upload'}>
          <div className="field">
            <label className="field__label" htmlFor="fileInput">{t('file.choose')}</label>
            <div className="input-affix file-picker" role="button" tabIndex={0}
              aria-describedby={uploadError ? 'upload-error' : 'upload-hint'}
              aria-invalid={Boolean(uploadError)}
              onClick={() => document.getElementById('fileInput')?.click()}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  document.getElementById('fileInput')?.click();
                }
              }}>
              <Icon name="file" className="input-affix__icon" />
              <span className="input file-picker__text">
                <bdi>{file ? file.name : t('file.choose')}</bdi>
              </span>
              <input id="fileInput" type="file" className="sr-only" accept=".csv,.xlsx,.xls"
                aria-label={t('file.inputLabel')}
                disabled={pending !== null}
                onChange={(event) => {
                  setFile(event.target.files?.[0] ?? null);
                  clearErrors('upload');
                }} />
              <span className="input-affix__suffix">{t('file.browse')}</span>
            </div>
            <p id="upload-hint" className="field__hint">{t('file.hint')}</p>
            {uploadError && <p className="form-error" id="upload-error" role="alert">{uploadError}</p>}
          </div>
          <Button type="submit" variant="primary" icon="arrowUp"
            disabled={!file || pending !== null} loading={pending === 'upload'} loadingLabel={t('file.uploading')}>
            {t('file.submit')}
          </Button>
        </form>
        <div id="datasetStatus" className="dataset-status t-body" role="status">
          <p><bdi>{dataset?.dataset_name ?? t('file.empty')}</bdi></p>
          {dataset && <dl className="dataset-figures">
            <div><dt className="t-caption">{t('file.rows')}</dt><dd className="t-h3 tabular"><bdi>{formatNumber(dataset.rows)}</bdi></dd></div>
            <div><dt className="t-caption">{t('file.columns')}</dt><dd className="t-h3 tabular"><bdi>{formatNumber(dataset.columns)}</bdi></dd></div>
          </dl>}
        </div>
      </section>

      <section className="side-section" aria-labelledby="tools-heading">
        <h2 id="tools-heading" className="t-h3">{t('tools.title')}</h2>
        <div className="tools-grid">
          {ACTIONS.map(({ labelKey, promptKey, icon }) => (
            <Button variant="glass" className="btn--solid t-ui" icon={icon} key={labelKey}
              disabled={!dataset || pending !== null}
              onClick={() => void sendPrompt(t(promptKey))}>
              {t(labelKey)}
            </Button>
          ))}
        </div>
        <Button id="undoBtn" icon="clock" variant="glass" className="t-ui undo-btn"
          disabled={!canUndo || pending !== null} loading={pending === 'undo'} loadingLabel={t('tools.undoing')}
          onClick={handleUndo}>
          {t('tools.undo')}
        </Button>
      </section>

      <section className="side-section" aria-labelledby="export-heading">
        <h2 id="export-heading" className="t-h3">{t('exports.title')}</h2>
        <div className="exports-row">
          {EXPORTS.map(({ format, labelKey }) => dataset && sessionId && pending === null ? (
            <a key={format} className="btn btn--solid t-ui" href={getExportUrl(sessionId, format)} download>{t(labelKey)}</a>
          ) : <Button key={format} variant="glass" className="btn--solid t-ui" disabled>{t(labelKey)}</Button>)}
        </div>
      </section>

      <ProviderSettings
        provider={provider} providerStatus={providerStatus}
        busy={providerBusy} error={providerError}
        preset={preset} setPreset={setPreset}
        baseUrl={baseUrl} setBaseUrl={setBaseUrl}
        apiKey={apiKey} setApiKey={setApiKey}
        onConnect={handleConnect} onSelectModel={handleSelectModel}
        onEdit={() => clearErrors('provider')}
      />
    </Glass>
  );
}

interface ProviderSettingsProps {
  provider: Workspace['provider'];
  providerStatus: ReactNode;
  busy: boolean;
  error: string;
  preset: string;
  setPreset: (value: string) => void;
  baseUrl: string;
  setBaseUrl: (value: string) => void;
  apiKey: string;
  setApiKey: (value: string) => void;
  onConnect: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  onSelectModel: (model: string) => Promise<void>;
  onEdit: () => void;
}

/** Collapsible LLM provider connection form (lives inside the dataset panel). */
function ProviderSettings({
  provider, providerStatus, busy, error, preset, setPreset,
  baseUrl, setBaseUrl, apiKey, setApiKey, onConnect, onSelectModel, onEdit,
}: ProviderSettingsProps) {
  return (
    <Glass thick className="provider" aria-label={t('provider.title')}>
      <details id="provider">
        <summary className="provider__summary t-h3">{t('provider.title')}</summary>
        <p className="t-caption provider__status">{providerStatus}</p>
        <p className="t-caption provider__privacy">{t('provider.privacy')}</p>
        <form onSubmit={onConnect} className="form provider__form">
          <div className="field">
            <label className="field__label" htmlFor="provider-select">{t('provider.label')}</label>
            <Select id="provider-select" value={preset} disabled={busy} onChange={(event) => {
              const value = event.target.value;
              setPreset(value);
              setBaseUrl(PROVIDERS.find(({ id }) => id === value)?.url ?? '');
              onEdit();
            }}>
              {PROVIDERS.map((item) => <option key={item.id} value={item.id}>{providerLabel(item)}</option>)}
            </Select>
          </div>
          <div className="field">
            <label className="field__label" htmlFor="apiBaseUrlInput">{t('provider.baseUrl')}</label>
            <TextInput id="apiBaseUrlInput" type="url" required dir="ltr" value={baseUrl}
              placeholder="https://api.openai.com/v1" aria-invalid={Boolean(error)}
              aria-describedby={error ? 'provider-error' : undefined}
              onChange={(event) => { setBaseUrl(event.target.value); onEdit(); }} />
          </div>
          <div className="field">
            <label className="field__label" htmlFor="apiKeyInput">{t('provider.apiKey')}</label>
            <PasswordInput id="apiKeyInput" dir="ltr" value={apiKey} autoComplete="off"
              placeholder={provider?.connected ? '•••••••• (محفوظ ومفعّل على الخادم)' : 'sk-...'}
              onChange={(event) => { setApiKey(event.target.value); onEdit(); }} />
          </div>
          <Button type="submit" variant="primary" loading={busy} loadingLabel={t('provider.connecting')}>
            {t('provider.connect')}
          </Button>
          {error && <p id="provider-error" className="form-error" role="alert">{error}</p>}
          {Boolean(provider?.models.length) && (
            <div className="field">
              <label className="field__label" htmlFor="llmModelSelect">{t('provider.model')}</label>
              <Select id="llmModelSelect" dir="ltr" value={provider?.active_model} disabled={busy}
                onChange={(event) => void onSelectModel(event.target.value)}>
                {provider?.models.map((model) => <option key={model} value={model}>{model}</option>)}
              </Select>
            </div>
          )}
        </form>
      </details>
    </Glass>
  );
}
