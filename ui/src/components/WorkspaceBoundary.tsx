import { Component, type ReactNode } from 'react';
import { Card } from '../asaas-ui/ui/Glass';
import { Button } from '../asaas-ui/ui/Button';
import { t } from '../content';

/** Route-level error boundary: a render failure shows a way back instead of a blank page. */
export default class WorkspaceBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="container boundary" style={{ paddingBlock: 'var(--space-8)' }}>
        <Card title={t('boundary.title')}>
          <Button variant="primary" onClick={() => window.location.href = '/'}>{t('boundary.retry')}</Button>
        </Card>
      </main>
    );
  }
}
