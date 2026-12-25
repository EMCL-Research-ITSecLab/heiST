import { useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Card, ResourceState } from '../../components/ui.tsx';
import { number, payload, text, type Row } from '../../lib/data.ts';
import { useI18n } from '../../lib/i18n.tsx';
import { useResource } from '../../lib/state.tsx';

const ranges = ['week', 'month', 'year'] as const;
type Range = (typeof ranges)[number];

export function DashboardProgress({ weekly }: { weekly: Row }) {
  const { t } = useI18n();
  const [range, setRange] = useState<Range>('week');
  const names = {
    week: t('dashboard.week'),
    month: t('dashboard.month'),
    year: t('dashboard.year'),
  };
  return (
    <Card
      title={t('dashboard.pointsEarnedOverTime')}
      className="dashboard-panel dashboard-trend"
      action={
        <div className="dashboard-periods" role="group" aria-label={t('community.timePeriod')}>
          {ranges.map((item) => (
            <Button
              key={item}
              type="button"
              variant={range === item ? 'secondary' : 'ghost'}
              size="sm"
              className={range === item ? 'bg-subtle text-ink' : 'text-muted-foreground'}
              aria-pressed={range === item}
              onClick={() => setRange(item)}
            >
              {names[item]}
            </Button>
          ))}
        </div>
      }
    >
      {range === 'week' ? (
        <PointsChart data={weekly} range={range} />
      ) : (
        <TimelineRange key={range} range={range} />
      )}
    </Card>
  );
}

function TimelineRange({ range }: { range: Exclude<Range, 'week'> }) {
  const resource = useResource('/api/dashboard?data_type=timeline&range=' + range);
  return (
    <ResourceState {...resource}>
      <PointsChart data={payload(resource.data)} range={range} />
    </ResourceState>
  );
}

function PointsChart({ data, range }: { data: Row; range: Range }) {
  const { t, language } = useI18n();
  const [selected, setSelected] = useState<number | null>(null);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const labels = Array.isArray(data.labels) ? data.labels : [];
  const points = Array.isArray(data.points) ? data.points : [];
  const samples = labels.slice(0, points.length).map((label, index) => ({
    label: text(label),
    points: Math.max(0, number(points[index])),
  }));
  const active = selected === null ? samples.length - 1 : Math.min(selected, samples.length - 1);
  const peak = Math.max(0, ...samples.map((sample) => sample.points));
  const total = samples.reduce((sum, sample) => sum + sample.points, 0);
  const format = new Intl.NumberFormat(language);
  const axisFormat = new Intl.NumberFormat(language, { notation: 'compact' });
  const dayFormat = new Intl.DateTimeFormat(language, {
    month: 'short',
    ...(range === 'year' ? { year: '2-digit' } : { day: 'numeric' }),
    timeZone: 'UTC',
  });
  const detailsFormat = new Intl.DateTimeFormat(language, {
    month: 'long',
    year: 'numeric',
    ...(range === 'year' ? {} : { day: 'numeric' }),
    timeZone: 'UTC',
  });
  const sampleDate = (label: string, formatter: Intl.DateTimeFormat) => {
    if (!/^\d{4}-\d{2}(-\d{2})?$/.test(label)) return label;
    const time = Date.parse(label.length === 7 ? label + '-01' : label);
    return Number.isNaN(time) ? label : formatter.format(time);
  };

  if (!peak) {
    return <p className="dashboard-empty">{t('dashboard.noPointsInPeriod')}</p>;
  }
  const step = Math.max(1, Math.ceil(peak / 4));
  const top = step * 4;
  const interval = Math.ceil(samples.length / (range === 'week' ? 7 : 5));

  return (
    <>
      <div className="dashboard-chart-summary">
        <p>
          <strong>{format.format(total)}</strong> {t('dashboard.pointsInPeriod')}
        </p>
        <p aria-live="polite">
          {t('dashboard.chartSample', {
            date: sampleDate(samples[active].label, detailsFormat),
            points: format.format(samples[active].points),
          })}
        </p>
      </div>
      <div
        className="dashboard-chart"
        role="group"
        aria-label={t('dashboard.pointsEarnedOverTime')}
      >
        <div className="dashboard-chart-scale" aria-hidden="true">
          {[4, 3, 2, 1, 0].map((tick) => (
            <span key={tick}>{axisFormat.format(tick * step)}</span>
          ))}
        </div>
        <div className="dashboard-chart-area">
          <div className="dashboard-chart-columns">
            {samples.map((sample, index) => (
              <Button
                variant="ghost"
                key={sample.label + index}
                type="button"
                ref={(element) => {
                  buttons.current[index] = element;
                }}
                tabIndex={active === index ? 0 : -1}
                aria-label={t('dashboard.chartSample', {
                  date: sampleDate(sample.label, detailsFormat),
                  points: format.format(sample.points),
                })}
                aria-pressed={active === index}
                onFocus={() => setSelected(index)}
                onClick={() => setSelected(index)}
                onKeyDown={(event) => {
                  const destination = {
                    ArrowLeft: index - 1,
                    ArrowRight: index + 1,
                    Home: 0,
                    End: samples.length - 1,
                  }[event.key];
                  if (destination === undefined) return;
                  event.preventDefault();
                  buttons.current[Math.max(0, Math.min(samples.length - 1, destination))]?.focus();
                }}
              >
                <span
                  aria-hidden="true"
                  style={{ height: Math.max(2, (sample.points / top) * 100) + '%' }}
                />
              </Button>
            ))}
          </div>
          <div
            className="dashboard-chart-labels"
            data-dense={samples.length > 7 || undefined}
            aria-hidden="true"
          >
            {samples.map((sample, index) => (
              <span key={sample.label + index}>
                {index % interval === 0 && sampleDate(sample.label, dayFormat)}
              </span>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
