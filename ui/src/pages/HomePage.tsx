import { useEffect } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { AssistantWidget } from '../asaas-ui/assistant/AssistantWidget';
import type { AssistantAnswer, AssistantMessage } from '../asaas-ui/assistant/AssistantPanel';
import { Icon } from '../asaas-ui/ui/Icon';
import { Button } from '../asaas-ui/ui/Button';
import { ConfirmDialog } from '../asaas-ui/ui/ConfirmDialog';
import { SiteHeader } from '../asaas-ui/ui/SiteHeader';
import { useTheme } from '../asaas-ui/lib/useTheme';
import { t } from '../content';
import { chatWithAgent, createSession } from '../lib/api';
import { useWorkspace } from '../lib/workspace';
import { DatasetPanel } from '../components/DatasetPanel';
import { EvidencePanel } from '../components/EvidencePanel';
import { ChatPanel } from '../components/ChatPanel';

/** The single workspace screen: header, hero, dataset panel, evidence and chat. */
export default function HomePage() {
  const ws = useWorkspace();
  const [theme, toggleTheme] = useTheme();
  const { dataset, pending, proposal, proposalError, providerConnected, setProposal, handleConfirmClean } = ws;

  useEffect(() => {
    document.title = t('doc.title');
    const meta = document.querySelector('meta[name="description"]');
    meta?.setAttribute('content', t('doc.description'));
  }, []);

  const themeLabel = theme === 'dark' ? t('theme.toLight') : t('theme.toDark');

  async function handleAssistantAsk(history: AssistantMessage[]): Promise<AssistantAnswer> {
    const lastUser = [...history].reverse().find((m) => m.role === 'user');
    const prompt = lastUser?.content?.trim() || t('tools.explore');
    const sid = ws.sessionId ?? (await createSession()).id;
    const res = await chatWithAgent(sid, prompt, () => {});
    return {
      reply: res.reply,
      status: res.verification?.verified ? undefined : 'unverified',
    };
  }

  return (
    <div>
      <SiteHeader
        brand={
          <Link to="/" className="site-header__brand">
            <img src={theme === 'dark' ? '/logo-light.png' : '/logo-dark.png'} alt="" width="28" height="28" />
            <span>أساس <span className="brand-sub">الذكاء الاصطناعي</span></span>
          </Link>
        }
        nav={
          <>
            <NavLink to="/" end>{t('nav.home')}</NavLink>
            <a href="/docs" target="_blank" rel="noreferrer" className="site-nav__link">
              {t('nav.docs')} <bdi dir="ltr">API</bdi>
            </a>
          </>
        }
        actions={<Button variant="glass" size="sm" className="site-header__action" label={themeLabel}
          icon={theme === 'dark' ? 'sun' : 'moon'} onClick={toggleTheme} />}
      />

      <main className="container">
        <div className="cluster page-head">
          <div className="page-head__intro">
            <h1 className="display swash">{t('hero.title')}</h1>
            <p className="t-lead">{t('hero.lead')}</p>
          </div>
          <a className="btn btn--glass t-ui" href="#provider" onClick={() => {
            const details = document.getElementById('provider');
            if (details instanceof HTMLDetailsElement) {
              details.open = true;
              details.querySelector('summary')?.focus();
            }
          }}>
            <Icon name={providerConnected ? 'checkCircle' : 'file'} />
            {providerConnected ? t('hero.providerConnected') : t('hero.localAnalysis')}
          </a>
        </div>

        <div className="workspace-grid">
          <DatasetPanel ws={ws} />
          <div className="workspace-main">
            <EvidencePanel dataset={dataset} chart={ws.chart} view={ws.view} onView={ws.setView} loading={pending === 'upload'} />
            <ChatPanel ws={ws} />
          </div>
        </div>

        <footer className="dd-footer">
          <p>
            {t('brand.tagline')} ·{' '}
            <a href="https://ai-asaas.com" target="_blank" rel="noreferrer">
              <bdi dir="ltr">ai-asaas.com</bdi>
            </a>
          </p>
        </footer>
      </main>

      {proposal && <ConfirmDialog title={proposal.title} confirmLabel={t('proposal.confirm')} tone="primary"
        onConfirm={handleConfirmClean} onClose={() => { if (!pending) setProposal(null); }}
        pending={pending === 'clean'} error={proposalError}>
        {proposal.description}
      </ConfirmDialog>}

      <AssistantWidget
        ask={handleAssistantAsk}
        user={{ id: 'asaas_user', displayName: 'مستخدم أساس' }}
        title="وكيل أساس"
        subtitle="محقق البيانات الموثّق"
        placeholder="اسأل وكيل أساس عن بياناتك"
        suggestions={[
          t('tools.explore'),
          t('tools.quality'),
          t('tools.clean'),
          t('tools.chart'),
        ]}
      />
    </div>
  );
}
