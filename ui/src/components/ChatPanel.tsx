import type { FormEvent, KeyboardEvent } from 'react';
import { AssistantFace } from '../asaas-ui/assistant/AssistantAvatar';
import { Icon } from '../asaas-ui/ui/Icon';
import { Button } from '../asaas-ui/ui/Button';
import { Card } from '../asaas-ui/ui/Glass';
import { TextArea } from '../asaas-ui/ui/Field';
import { t } from '../content';
import type { Workspace } from '../lib/workspace';

interface ChatPanelProps {
  ws: Workspace;
}

/** Right column bottom: the analysis conversation log and composer. */
export function ChatPanel({ ws }: ChatPanelProps) {
  const {
    dataset, messages, draft, setDraft, pending, liveReply, actionError,
    providerConnected, sendPrompt, logRef,
  } = ws;
  const canChat = Boolean(dataset || providerConnected);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (draft.trim() && !pending && canChat) {
      void sendPrompt(draft);
      setDraft('');
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <Card className="chat" aria-labelledby="chat-heading">
      <header className="chat__head">
        <h2 id="chat-heading" className="chat__title t-h3">
          <AssistantFace size="sm" mood={pending === 'chat' ? 'waiting' : 'happy'} />
          <span>{t('chat.title')}</span>
        </h2>
        <span className="t-caption">{t('chat.hint')}</span>
      </header>
      <div className="chat__log" id="chatBox" ref={logRef} role="log" aria-label={t('chat.title')}>
        {messages.length === 0 && <p className="chat__empty t-body">
          {dataset ? t('chat.emptyWithData') : t('chat.emptyNoData')}
        </p>}
        {messages.map((message) => (
          <article key={message.id} className={`chat__msg${message.role === 'user' ? ' chat__msg--user' : ''}`}>
            <header className="chat__meta">
              <span>{message.role === 'user' ? t('chat.you') : t('chat.agent')}</span>
              {message.evidence && <span className={`chat__evidence${message.verified === false ? ' chat__evidence--failed' : ''}`}>
                <Icon name={message.verified === undefined ? 'clock' : message.verified ? 'checkCircle' : 'alert'} />
                {message.evidence}
              </span>}
            </header>
            <p dir="auto" className="chat__text">{message.text}</p>
          </article>
        ))}
        {pending === 'chat' && <p className="t-caption chat__working" role="status">
          {liveReply?.text || liveReply?.status || t('chat.working')}
        </p>}
      </div>
      <form className="chat__composer" onSubmit={handleSubmit}>
        {actionError && <p className="form-error" role="alert">{actionError}</p>}
        <label htmlFor="msgInput" className="sr-only">{t('chat.inputLabel')}</label>
        <div className="chat__row">
          <TextArea id="msgInput" rows={2} maxLength={4000} value={draft} disabled={!canChat}
            placeholder={dataset ? t('chat.placeholderWithData') : providerConnected ? 'اسأل أي سؤال عام أو ارفع ملفاً لتحليله' : t('chat.placeholderNoData')}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown} />
          <Button type="submit" variant="primary" className="chat__send"
            disabled={!canChat || !draft.trim() || pending !== null}>
            {t('chat.send')}
          </Button>
        </div>
      </form>
    </Card>
  );
}
