import { type CSSProperties, useState } from 'react';
import { Icon } from '../asaas-ui/ui/Icon';
import { Button } from '../asaas-ui/ui/Button';
import { Card } from '../asaas-ui/ui/Glass';
import { Skeleton } from '../asaas-ui/ui/Skeleton';
import { formatNumber } from '../asaas-ui/lib/format';
import type { ChartSpec, UploadResponse } from '../lib/api';
import { t } from '../content';

interface EvidencePanelProps {
  dataset: UploadResponse | null;
  chart: ChartSpec | null;
  view: 'table' | 'chart';
  onView: (view: 'table' | 'chart') => void;
  loading: boolean;
}

const CHART_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
  'var(--chart-7)',
  'var(--chart-8)',
];

function Chart({ chart }: { chart: ChartSpec }) {
  const [styleMode, setStyleMode] = useState<'donut' | 'columns'>('donut');
  const [activeIndex, setActiveIndex] = useState<number | null>(null);

  const items = chart.labels.map((label, idx) => ({
    label,
    value: Math.max(0, Number(chart.values[idx] ?? 0)),
    raw: Number(chart.values[idx] ?? 0),
    color: CHART_COLORS[idx % CHART_COLORS.length],
    index: idx,
  }));

  const total = items.reduce((acc, item) => acc + item.value, 0) || 1;
  const maxVal = Math.max(...items.map((i) => i.value), 1);

  const radius = 84;
  const circumference = 2 * Math.PI * radius;
  let offsetAcc = 0;
  const segments = items.map((item) => {
    const frac = item.value / total;
    const len = frac * circumference;
    const seg = { ...item, pct: Math.round(frac * 100), dashArray: `${len} ${circumference}`, dashOffset: -offsetAcc };
    offsetAcc += len;
    return seg;
  });

  const activeSeg = activeIndex !== null ? segments[activeIndex] : null;
  const splitAt = Math.ceil(segments.length / 2);
  const rightCol = segments.slice(0, splitAt);
  const leftCol = segments.slice(splitAt);

  const renderPill = (seg: (typeof segments)[number]) => (
    <button
      type="button"
      key={seg.index}
      className="infographic-pill"
      data-active={activeIndex === seg.index}
      style={{ '--pill-color': seg.color } as CSSProperties}
      onMouseEnter={() => setActiveIndex(seg.index)}
      onMouseLeave={() => setActiveIndex(null)}
      onFocus={() => setActiveIndex(seg.index)}
      onBlur={() => setActiveIndex(null)}
      onClick={() => setActiveIndex(activeIndex === seg.index ? null : seg.index)}
    >
      <span className="infographic-num">{seg.index + 1}</span>
      <span className="infographic-meta">
        <span className="infographic-name" title={seg.label}><bdi>{seg.label}</bdi></span>
        <span className="infographic-val">
          <bdi dir="ltr">{formatNumber(seg.raw)}</bdi> · <bdi dir="ltr">{seg.pct}%</bdi>
        </span>
      </span>
    </button>
  );

  return (
    <figure id="chartWrap" className="chart" aria-labelledby="chart-caption">
      <div className="chart-head-row">
        <figcaption id="chart-caption" className="t-h3 chart__caption">
          {chart.x_column ? `${t('evidence.chartSum')} ` : `${t('evidence.chartValues')} `}
          <bdi>{chart.y_column}</bdi>
          {chart.x_column && <> {t('evidence.chartBy')} <bdi>{chart.x_column}</bdi></>}
        </figcaption>
        <div className="chart-mode-pills" role="group" aria-label="نمط الرسم البياني">
          <Button size="sm" variant={styleMode === 'donut' ? 'primary' : 'glass'} onClick={() => setStyleMode('donut')}>
            حلقي حديث
          </Button>
          <Button size="sm" variant={styleMode === 'columns' ? 'primary' : 'glass'} onClick={() => setStyleMode('columns')}>
            أعمدة حديثة
          </Button>
        </div>
      </div>

      {styleMode === 'donut' ? (
        <div className="infographic-grid">
          <div className="infographic-col">{rightCol.map(renderPill)}</div>
          <div className="donut-wrap">
            <svg viewBox="0 0 220 220" className="donut-svg" aria-hidden="true">
              <circle cx="110" cy="110" r="103" fill="none" stroke="var(--hairline)" strokeWidth="1.5" strokeDasharray="6 5" />
              {segments.map((seg) => (
                <circle
                  key={seg.index}
                  cx="110"
                  cy="110"
                  r={radius}
                  className="donut-seg"
                  stroke={seg.color}
                  strokeDasharray={seg.dashArray}
                  strokeDashoffset={seg.dashOffset}
                  data-active={activeIndex === seg.index}
                  data-dim={activeIndex !== null && activeIndex !== seg.index}
                  onMouseEnter={() => setActiveIndex(seg.index)}
                  onMouseLeave={() => setActiveIndex(null)}
                />
              ))}
            </svg>
            <div className="donut-center">
              <span className="donut-center__lbl">
                <bdi>{activeSeg ? activeSeg.label : 'الإجمالي'}</bdi>
              </span>
              <span className="donut-center__val">
                <bdi dir="ltr">{formatNumber(activeSeg ? activeSeg.raw : total)}</bdi>
              </span>
              {activeSeg && (
                <span className="donut-center__lbl">
                  <bdi dir="ltr">{activeSeg.pct}%</bdi>
                </span>
              )}
            </div>
          </div>
          <div className="infographic-col">{leftCol.map(renderPill)}</div>
        </div>
      ) : (
        <div className="vcols-grid">
          {segments.map((seg) => {
            const hPct = Math.max(8, Math.round((seg.value / maxVal) * 100));
            return (
              <div key={seg.index} className="vcol-item" style={{ '--pill-color': seg.color } as CSSProperties}>
                <span className="infographic-val"><bdi dir="ltr">{formatNumber(seg.raw)}</bdi></span>
                <div className="vcol-track">
                  <div className="vcol-bar" style={{ blockSize: `${hPct}%` }} />
                </div>
                <span className="infographic-name" title={seg.label}><bdi>{seg.label}</bdi></span>
                <span className="t-caption"><bdi dir="ltr">{seg.pct}%</bdi></span>
              </div>
            );
          })}
        </div>
      )}
    </figure>
  );
}

/** Right column top: table preview or chart evidence with a view switcher. */
export function EvidencePanel({ dataset, chart, view, onView, loading }: EvidencePanelProps) {
  return (
    <Card className="evidence" aria-labelledby="data-heading" aria-busy={loading}>
      <header className="evidence__head">
        <h2 id="data-heading" className="t-h3">{t('evidence.title')}</h2>
        <div className="view-controls" role="group" aria-label={t('evidence.viewLabel')}>
          <Button variant={view === 'table' ? 'primary' : 'glass'} aria-pressed={view === 'table'} onClick={() => onView('table')}>{t('evidence.viewTable')}</Button>
          <Button variant={view === 'chart' ? 'primary' : 'glass'} aria-pressed={view === 'chart'} disabled={!chart} onClick={() => onView('chart')}>{t('evidence.viewChart')}</Button>
        </div>
      </header>
      {loading && !dataset ? (
        <div className="evidence-loading" role="status">
          <p>{t('evidence.loading')}</p>
          <Skeleton height={36} count={3} shape="row" />
        </div>
      ) : view === 'chart' && chart ? <Chart chart={chart} /> : dataset && dataset.table_preview.length ? (
        <div id="tableWrap" className="table-wrap evidence__table" tabIndex={0} role="region" aria-label={t('evidence.title')}>
          <table className="table">
            <caption className="t-caption">
              {t('evidence.captionPrefix')} <bdi>{formatNumber(dataset.table_preview.length)}</bdi> {t('evidence.captionSuffix')}
            </caption>
            <thead>
              <tr>{dataset.column_names.map((column) => <th scope="col" key={column}><bdi>{column}</bdi></th>)}</tr>
            </thead>
            <tbody>
              {dataset.table_preview.map((row, index) => (
                <tr key={index}>{dataset.column_names.map((column) => (
                  <td key={column}>
                    {row[column] === null || row[column] === undefined
                      ? <span className="cell-empty">{t('evidence.emptyCell')}</span>
                      : <bdi>{typeof row[column] === 'number' ? formatNumber(row[column]) : String(row[column])}</bdi>}
                  </td>
                ))}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="evidence-empty">
          <div className="evidence-empty__icon">
            <Icon name="grid" />
          </div>
          <p className="evidence-empty__title">
            {loading ? t('evidence.loading') : dataset ? t('evidence.noRows') : t('evidence.empty')}
          </p>
          {!loading && !dataset && <span className="t-caption">{t('evidence.noRowsHint')}</span>}
        </div>
      )}
    </Card>
  );
}
