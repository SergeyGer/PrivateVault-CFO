import { useId } from 'react';
import type { ReactNode } from 'react';
import {
  assetClassLabel,
  cx,
  formatMoney,
  formatMoneyCompact,
  formatMonth,
} from '../format';
import type {
  AllocationSlice,
  AnswerChart,
  CashflowMonth,
  ScenarioMonthlyRow,
} from '../types';
import { PrettyJson } from './ui';

/* --------------------------------------------------------------- helpers */

interface Domain {
  min: number;
  max: number;
  ticks: number[];
}

function niceDomain(values: number[]): Domain {
  let min = Math.min(0, ...values);
  let max = Math.max(0, ...values);
  if (!Number.isFinite(min)) min = 0;
  if (!Number.isFinite(max)) max = 0;
  if (min === max) {
    if (max === 0) max = 100;
    else {
      min = Math.min(0, min * 1.1);
      max = max * 1.1 || 1;
    }
  }
  const span = max - min || 1;
  const rawStep = span / 4;
  const magnitude = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const normalized = rawStep / magnitude;
  const factor =
    normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 5 ? 5 : 10;
  const step = factor * magnitude;
  const niceMin = Math.floor(min / step) * step;
  const niceMax = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let value = niceMin; value <= niceMax + step / 2; value += step) {
    ticks.push(Math.round(value));
  }
  return { min: niceMin, max: niceMax, ticks };
}

function safeNumber(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

/* --------------------------------------------------------- data table bits */

function ChartTable({ caption, headers, rows }: { caption: string; headers: string[]; rows: ReactNode[][] }) {
  return (
    <details className="chart-table">
      <summary>View chart data as a table</summary>
      <div className="table-wrap">
        <table className="data-table compact">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr>
              {headers.map((header) => (
                <th key={header} scope="col">
                  {header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function Legend({ items }: { items: Array<{ label: string; color: string; dashed?: boolean }> }) {
  return (
    <ul className="legend">
      {items.map((item) => (
        <li key={item.label}>
          <span
            className={cx('legend-swatch', item.dashed && 'dashed')}
            style={{ background: item.dashed ? 'transparent' : item.color, borderColor: item.color }}
            aria-hidden="true"
          />
          {item.label}
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------------------------------------- cash-flow chart */

export function CashflowChart({
  data,
  currency = 'EUR',
}: {
  data: CashflowMonth[];
  currency?: string;
}) {
  const titleId = useId();
  const descId = useId();
  const months = data.filter((row) => row && typeof row.month === 'string');
  if (months.length === 0) {
    return <p className="chart-empty">No cash-flow history has been recorded yet.</p>;
  }

  const width = 760;
  const height = 280;
  const left = 64;
  const right = 18;
  const top = 18;
  const bottom = 40;
  const plotW = width - left - right;
  const plotH = height - top - bottom;
  const income = months.map((row) => safeNumber(row.income_minor));
  const expenses = months.map((row) => safeNumber(row.expenses_minor));
  const net = months.map((row) =>
    typeof row.net_minor === 'number' ? row.net_minor : safeNumber(row.income_minor) - safeNumber(row.expenses_minor),
  );
  const domain = niceDomain([...income, ...expenses, ...net]);
  const y = (value: number) => top + ((domain.max - value) / (domain.max - domain.min)) * plotH;
  const zeroY = y(0);
  const groupW = plotW / months.length;
  const barW = Math.max(3, Math.min(15, groupW * 0.28));
  const xCenter = (index: number) => left + groupW * (index + 0.5);
  const netPoints = net.map((value, index) => `${xCenter(index).toFixed(1)},${y(value).toFixed(1)}`).join(' ');
  const showEvery = months.length > 12 ? Math.ceil(months.length / 12) : 1;
  const firstMonth = months[0]?.month ?? '';
  const lastMonth = months[months.length - 1]?.month ?? '';

  return (
    <figure className="chart-figure">
      <svg
        className="chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-labelledby={`${titleId} ${descId}`}
        preserveAspectRatio="xMidYMid meet"
      >
        <title id={titleId}>Monthly income, expenses and net savings</title>
        <desc id={descId}>
          Grouped bars showing income and expenses per month with a net savings line, from {firstMonth} to{' '}
          {lastMonth}. Exact values are available in the data table below.
        </desc>
        {domain.ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={left}
              x2={width - right}
              y1={y(tick)}
              y2={y(tick)}
              stroke="var(--chart-grid)"
              strokeWidth={1}
            />
            <text x={left - 10} y={y(tick) + 3.5} textAnchor="end" className="chart-axis-label">
              {formatMoneyCompact(tick, currency)}
            </text>
          </g>
        ))}
        <line x1={left} x2={width - right} y1={zeroY} y2={zeroY} stroke="var(--chart-axis)" strokeWidth={1} />
        {months.map((row, index) => {
          const center = xCenter(index);
          const incomeVal = income[index] ?? 0;
          const expenseVal = expenses[index] ?? 0;
          const incomeY = y(incomeVal);
          const expenseY = y(expenseVal);
          const incomeTop = Math.min(incomeY, zeroY);
          const incomeHeight = Math.max(1, Math.abs(zeroY - incomeY));
          const expenseTop = Math.min(expenseY, zeroY);
          const expenseHeight = Math.max(1, Math.abs(zeroY - expenseY));
          return (
            <g key={row.month}>
              <rect
                x={center - barW - 1.5}
                y={incomeTop}
                width={barW}
                height={incomeHeight}
                rx={Math.min(3, barW / 2)}
                fill="var(--emerald)"
                opacity={0.92}
              >
                <title>{`${row.month}: income ${formatMoney(incomeVal, currency)}`}</title>
              </rect>
              <rect
                x={center + 1.5}
                y={expenseTop}
                width={barW}
                height={expenseHeight}
                rx={Math.min(3, barW / 2)}
                fill="var(--gold)"
                opacity={0.9}
              >
                <title>{`${row.month}: expenses ${formatMoney(expenseVal, currency)}`}</title>
              </rect>
              {index % showEvery === 0 ? (
                <text x={center} y={height - 14} textAnchor="middle" className="chart-axis-label">
                  {formatMonth(row.month)}
                </text>
              ) : null}
            </g>
          );
        })}
        <polyline
          points={netPoints}
          fill="none"
          stroke="var(--chart-net)"
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {net.map((value, index) => (
          <circle
            key={`net-${index}`}
            cx={xCenter(index)}
            cy={y(value)}
            r={months.length > 18 ? 1.8 : 3}
            fill="var(--ink-0)"
            stroke="var(--chart-net)"
            strokeWidth={1.8}
          >
            <title>{`${months[index]?.month ?? ''}: net ${formatMoney(value, currency)}`}</title>
          </circle>
        ))}
      </svg>
      <Legend
        items={[
          { label: 'Income', color: 'var(--emerald)' },
          { label: 'Expenses', color: 'var(--gold)' },
          { label: 'Net savings', color: 'var(--chart-net)' },
        ]}
      />
      <ChartTable
        caption="Monthly cash flow"
        headers={['Month', 'Income', 'Expenses', 'Net savings']}
        rows={months.map((row, index) => [
          formatMonth(row.month),
          <span className="num" key="i">
            {formatMoney(income[index], currency)}
          </span>,
          <span className="num" key="e">
            {formatMoney(expenses[index], currency)}
          </span>,
          <span className="num" key="n">
            {formatMoney(net[index], currency)}
          </span>,
        ])}
      />
    </figure>
  );
}

/* ---------------------------------------------------------- allocation donut */

const DONUT_COLORS = [
  'var(--emerald)',
  'var(--gold)',
  'var(--blue)',
  'var(--violet)',
  '#f08f7f',
  '#68c7c1',
  '#c7b7d9',
  '#93a4b5',
];

export function AllocationDonut({
  slices,
  currency = 'EUR',
}: {
  slices: AllocationSlice[];
  currency?: string;
}) {
  const usable = slices.filter((slice) => slice && typeof slice === 'object');
  const total = usable.reduce((sum, slice) => {
    if (typeof slice.value_minor === 'number') return sum + slice.value_minor;
    return sum;
  }, 0);
  if (usable.length === 0) {
    return <p className="chart-empty">No asset allocation is available yet.</p>;
  }

  const shares = usable.map((slice) => {
    if (typeof slice.share_pct === 'number' && Number.isFinite(slice.share_pct)) {
      return Math.max(0, slice.share_pct);
    }
    return total > 0 ? (safeNumber(slice.value_minor) / total) * 100 : 0;
  });
  const shareSum = shares.reduce((sum, share) => sum + share, 0) || 100;
  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;
  const arcs = usable.map((slice, index) => {
    const share = shares[index] ?? 0;
    const length = (share / shareSum) * circumference;
    const arc = {
      slice,
      share,
      length,
      offset,
      color: DONUT_COLORS[index % DONUT_COLORS.length] ?? 'var(--emerald)',
    };
    offset += length;
    return arc;
  });
  const summary = usable
    .map((slice, index) => `${assetClassLabel(slice.asset_class)} ${(shares[index] ?? 0).toFixed(1)}%`)
    .join(', ');

  return (
    <div className="donut-wrap">
      <svg
        className="donut-svg"
        viewBox="0 0 160 160"
        role="img"
        aria-label={`Asset allocation: ${summary}`}
      >
        <circle cx="80" cy="80" r={radius} fill="none" stroke="var(--chart-grid)" strokeWidth="18" />
        {arcs.map((arc) =>
          arc.length > 0 ? (
            <circle
              key={arc.slice.asset_class ?? String(arc.offset)}
              cx="80"
              cy="80"
              r={radius}
              fill="none"
              stroke={arc.color}
              strokeWidth="18"
              strokeDasharray={`${Math.max(0, arc.length - 1.5)} ${circumference}`}
              strokeDashoffset={-arc.offset}
              transform="rotate(-90 80 80)"
              strokeLinecap="butt"
            >
              <title>{`${assetClassLabel(arc.slice.asset_class)}: ${arc.share.toFixed(1)}% · ${formatMoney(arc.slice.value_minor, currency)}`}</title>
            </circle>
          ) : null,
        )}
        <text x="80" y="76" textAnchor="middle" className="donut-total">
          {formatMoneyCompact(total, currency)}
        </text>
        <text x="80" y="94" textAnchor="middle" className="donut-caption">
          invested &amp; held
        </text>
      </svg>
      <ul className="donut-legend">
        {arcs.map((arc) => (
          <li key={arc.slice.asset_class ?? String(arc.offset)}>
            <span className="legend-swatch" style={{ background: arc.color }} aria-hidden="true" />
            <span className="donut-legend-label">{assetClassLabel(arc.slice.asset_class)}</span>
            <span className="donut-legend-share">{arc.share.toFixed(1)}%</span>
            <span className="donut-legend-value">{formatMoney(arc.slice.value_minor, currency)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ----------------------------------------------------------- scenario chart */

function scenarioLine(
  rows: ScenarioMonthlyRow[],
  color: string,
  xAt: (index: number) => number,
  yAt: (value: number) => number,
  currency: string,
): ReactNode {
  const points = rows
    .map((row, index) => `${xAt(index).toFixed(1)},${yAt(safeNumber(row.ending_cash_minor)).toFixed(1)}`)
    .join(' ');
  return (
    <g>
      <polyline
        points={points}
        fill="none"
        stroke={color}
        strokeWidth={2.4}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      {rows.map((row, index) =>
        index === 0 || index === rows.length - 1 || rows.length <= 13 ? (
          <circle
            key={index}
            cx={xAt(index)}
            cy={yAt(safeNumber(row.ending_cash_minor))}
            r={3}
            fill="var(--ink-0)"
            stroke={color}
            strokeWidth={2}
          >
            <title>{`Month ${row.month_index ?? index + 1}: ${formatMoney(row.ending_cash_minor, currency)}`}</title>
          </circle>
        ) : null,
      )}
    </g>
  );
}

export function ScenarioChart({
  baseline,
  stress,
  stressLabel = 'Stress',
  currency = 'EUR',
}: {
  baseline: ScenarioMonthlyRow[];
  stress: ScenarioMonthlyRow[];
  stressLabel?: string;
  currency?: string;
}) {
  const titleId = useId();
  const descId = useId();
  const length = Math.max(baseline.length, stress.length);
  if (length === 0) return <p className="chart-empty">Run a scenario to see the cash path.</p>;

  const width = 760;
  const height = 280;
  const left = 64;
  const right = 18;
  const top = 18;
  const bottom = 40;
  const plotW = width - left - right;
  const plotH = height - top - bottom;
  const baseValues = baseline.map((row) => safeNumber(row.ending_cash_minor));
  const stressValues = stress.map((row) => safeNumber(row.ending_cash_minor));
  const domain = niceDomain([...baseValues, ...stressValues]);
  const yAt = (value: number) => top + ((domain.max - value) / (domain.max - domain.min)) * plotH;
  const xAt = (index: number) => (length === 1 ? left + plotW / 2 : left + (plotW * index) / (length - 1));
  const zeroY = yAt(0);
  const labels = Array.from({ length }, (_, index) => {
    const row = stress[index] ?? baseline[index];
    return row?.month ? formatMonth(row.month) : `M${row?.month_index ?? index + 1}`;
  });
  const step = labels.length > 12 ? Math.ceil(labels.length / 12) : 1;

  const tableRows = Array.from({ length }, (_, index) => [
    labels[index],
    formatMoney(baseline[index]?.ending_cash_minor, currency),
    formatMoney(stress[index]?.ending_cash_minor, currency),
  ]);

  return (
    <figure className="chart-figure">
      <svg
        className="chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-labelledby={`${titleId} ${descId}`}
        preserveAspectRatio="xMidYMid meet"
      >
        <title id={titleId}>Ending cash: baseline versus {stressLabel}</title>
        <desc id={descId}>
          Two lines comparing ending cash under the baseline and the stress scenario over {length} months. Exact
          values are in the data table below.
        </desc>
        {domain.ticks.map((tick) => (
          <g key={tick}>
            <line x1={left} x2={width - right} y1={yAt(tick)} y2={yAt(tick)} stroke="var(--chart-grid)" />
            <text x={left - 10} y={yAt(tick) + 3.5} textAnchor="end" className="chart-axis-label">
              {formatMoneyCompact(tick, currency)}
            </text>
          </g>
        ))}
        {domain.min < 0 && domain.max > 0 ? (
          <line x1={left} x2={width - right} y1={zeroY} y2={zeroY} stroke="var(--chart-shortfall)" strokeDasharray="4 5" />
        ) : null}
        {scenarioLine(baseline, 'var(--emerald)', xAt, yAt, currency)}
        {scenarioLine(stress, 'var(--gold)', xAt, yAt, currency)}
        {labels.map((label, index) =>
          index % step === 0 ? (
            <text key={`${label}-${index}`} x={xAt(index)} y={height - 14} textAnchor="middle" className="chart-axis-label">
              {label}
            </text>
          ) : null,
        )}
      </svg>
      <Legend
        items={[
          { label: 'Baseline', color: 'var(--emerald)' },
          { label: stressLabel, color: 'var(--gold)' },
        ]}
      />
      <ChartTable
        caption={`Ending cash: baseline versus ${stressLabel}`}
        headers={['Month', 'Baseline ending cash', `${stressLabel} ending cash`]}
        rows={tableRows}
      />
    </figure>
  );
}

/* -------------------------------------------------------- answer chart(s) */

export function AnswerChart({ chart, currency = 'EUR' }: { chart: AnswerChart; currency?: string }) {
  const titleId = useId();
  const rawPoints = (chart.series ?? chart.points ?? []).filter((point) => point && typeof point === 'object');
  const kind = (chart.type ?? '').toLowerCase();
  // The live local engine emits cashflow_history charts with income/expenses/net points.
  if (
    kind.includes('cashflow') &&
    rawPoints.some((point) => typeof point.income_minor === 'number' || typeof point.expenses_minor === 'number')
  ) {
    const data = rawPoints.map((point, index) => ({
      month: point.month ?? point.label ?? `M${index + 1}`,
      income_minor: safeNumber(point.income_minor),
      expenses_minor: safeNumber(point.expenses_minor),
      net_minor:
        typeof point.net_minor === 'number'
          ? point.net_minor
          : safeNumber(point.income_minor) - safeNumber(point.expenses_minor),
    }));
    return (
      <div className="answer-chart-wrap">
        {chart.title ? <h4 className="chart-title">{chart.title}</h4> : null}
        <CashflowChart data={data} currency={currency} />
      </div>
    );
  }
  const series = rawPoints.map((point) => ({
    ...point,
    value_minor:
      typeof point.value_minor === 'number'
        ? point.value_minor
        : typeof point.ending_cash_minor === 'number'
          ? point.ending_cash_minor
          : typeof point.net_minor === 'number'
            ? point.net_minor
            : typeof point.amount_minor === 'number'
              ? point.amount_minor
              : 0,
  }));
  if (series.length === 0) {
    return (
      <div className="answer-chart-fallback">
        <h4 className="subheading">{chart.title ?? 'Chart data'}</h4>
        <PrettyJson value={chart} />
      </div>
    );
  }
  const values = series.map((point) => safeNumber(point.value_minor));
  const domain = niceDomain(values);
  const width = 640;
  const height = 220;
  const left = 62;
  const right = 16;
  const top = 16;
  const bottom = 34;
  const plotW = width - left - right;
  const plotH = height - top - bottom;
  const yAt = (value: number) => top + ((domain.max - value) / (domain.max - domain.min)) * plotH;
  const n = series.length;
  const xCenter = (index: number) => left + (plotW * (index + 0.5)) / n;
  const xPoint = (index: number) => (n === 1 ? left + plotW / 2 : left + (plotW * index) / (n - 1));
  const barMode = kind.includes('bar') || kind.includes('allocation') || kind.includes('income');
  const points = values.map((value, index) => `${xPoint(index).toFixed(1)},${yAt(value).toFixed(1)}`).join(' ');
  const labels = series.map((point, index) => point.month ?? point.label ?? `M${index + 1}`);
  const step = labels.length > 10 ? Math.ceil(labels.length / 10) : 1;

  return (
    <figure className="chart-figure answer-chart">
      <figcaption className="chart-title">{chart.title ?? 'Scenario chart'}</figcaption>
      <svg
        className="chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-labelledby={titleId}
        preserveAspectRatio="xMidYMid meet"
      >
        <title id={titleId}>{chart.title ?? 'Advisor chart'}</title>
        {domain.ticks.map((tick) => (
          <g key={tick}>
            <line x1={left} x2={width - right} y1={yAt(tick)} y2={yAt(tick)} stroke="var(--chart-grid)" />
            <text x={left - 8} y={yAt(tick) + 3.5} textAnchor="end" className="chart-axis-label">
              {formatMoneyCompact(tick, currency)}
            </text>
          </g>
        ))}
        {barMode
          ? values.map((value, index) => {
              const zeroY = yAt(0);
              const barTop = Math.min(yAt(value), zeroY);
              const barH = Math.max(1, Math.abs(zeroY - yAt(value)));
              const barW = Math.min(26, (plotW / n) * 0.55);
              return (
                <rect
                  key={index}
                  x={xCenter(index) - barW / 2}
                  y={barTop}
                  width={barW}
                  height={barH}
                  rx={3}
                  fill="var(--emerald)"
                  opacity={0.88}
                >
                  <title>{`${labels[index]}: ${formatMoney(value, currency)}`}</title>
                </rect>
              );
            })
          : null}
        {!barMode ? (
          <>
            <polyline
              points={points}
              fill="none"
              stroke="var(--emerald)"
              strokeWidth={2.3}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
            {values.map((value, index) => (
              <circle key={index} cx={xPoint(index)} cy={yAt(value)} r={3.4} fill="var(--ink-0)" stroke="var(--emerald)" strokeWidth={2}>
                <title>{`${labels[index]}: ${formatMoney(value, currency)}`}</title>
              </circle>
            ))}
          </>
        ) : null}
        {labels.map((label, index) =>
          index % step === 0 ? (
            <text
              key={`${label}-${index}`}
              x={barMode ? xCenter(index) : xPoint(index)}
              y={height - 12}
              textAnchor="middle"
              className="chart-axis-label"
            >
              {label}
            </text>
          ) : null,
        )}
      </svg>
      <ChartTable
        caption={chart.title ?? 'Advisor chart data'}
        headers={['Period', 'Value']}
        rows={series.map((point, index) => [
          labels[index],
          formatMoney(point.value_minor, currency),
        ])}
      />
    </figure>
  );
}
