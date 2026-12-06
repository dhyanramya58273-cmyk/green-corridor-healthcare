/**
 * AI Analytics Page — Traffic Officer Dashboard
 * Five-section layout:
 *   A. Key performance indicators (connected to Mission History + Model Evaluation)
 *   B. AI queue clearance prediction (Actual vs Predicted chart)
 *   C. Model performance (Mathematical baseline vs LightGBM)
 *   D. Ambulance mission performance (Two-stage: Response to emergency vs Transport to hospital)
 *   E. AI decision history (Recommendations only — not physical signal commands)
 *
 * Data Honesty: Never fabricates MAE, RMSE, R^2, or sample counts when no
 * trained model evaluation data is connected.
 */

import { escapeHtml } from '../../shared/utils/dom.js';

let selectedDecisionId = null;

export function renderAnalyticsPage(container, state) {
  container.innerHTML = `<div id="analyticsRoot" style="display:flex;flex-direction:column;gap:14px;"></div>`;
  updateAnalyticsPage(state);
}

export function updateAnalyticsPage(state) {
  const root = document.getElementById('analyticsRoot');
  if (!root) return;

  const history = state?.history || [];
  const completed = history.filter((m) => m.status === 'Completed');
  const completedCount = completed.length;

  // Compute average response time from real mission timestamps if available
  const responseMins = completed
    .map((m) => m.responseMinutes)
    .filter((v) => typeof v === 'number' && !Number.isNaN(v));
  const avgResponseTxt = responseMins.length
    ? `${(responseMins.reduce((a, b) => a + b, 0) / responseMins.length).toFixed(1)} min`
    : '—';

  const evalData = state?.aiEvaluation || null;
  const lgbMetrics = evalData?.overall_test_metrics?.lightgbm || null;
  const baseMetrics = evalData?.overall_test_metrics?.mathematical_baseline || null;
  const testSamplesCount = evalData?.splits?.test_rows;
  const maeTxt = lgbMetrics?.mae_sec !== undefined ? `${lgbMetrics.mae_sec} s` : '—';
  const samplesTxt = testSamplesCount !== undefined ? String(testSamplesCount) : '—';

  const decisions = state?.aiDecisions || [];
  const dash = '—';

  root.innerHTML = `
    <!-- Compact Status Bar -->
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        <span style="font-size:12.5px;font-weight:600;color:var(--off-text-sec);">
          Scope: Bengaluru${evalData?.model_version ? ` &bull; Model: ${escapeHtml(evalData.model_version)}` : ''}
        </span>
      </div>
      <span class="off-badge ${evalData ? 'warning' : 'neutral'}">
        ${evalData ? 'SUMO-simulated held-out test set (No real-world labels)' : 'AI evaluation not connected'}
      </span>
    </div>

    <!-- A. Key Performance Indicators -->
    <div class="off-kpi-grid">
      <div class="off-kpi-card">
        <div class="off-kpi-label">Completed missions</div>
        <div class="off-kpi-value" style="color:var(--off-green);">${completedCount}</div>
      </div>
      <div class="off-kpi-card">
        <div class="off-kpi-label">Average response time</div>
        <div class="off-kpi-value">${escapeHtml(avgResponseTxt)}</div>
      </div>
      <div class="off-kpi-card">
        <div class="off-kpi-label">Queue prediction error (MAE)</div>
        <div class="off-kpi-value">${escapeHtml(maeTxt)}</div>
      </div>
      <div class="off-kpi-card">
        <div class="off-kpi-label">Evaluated samples</div>
        <div class="off-kpi-value">${escapeHtml(samplesTxt)}</div>
      </div>
    </div>

    <!-- B. AI Queue Clearance Prediction & C. Model Performance -->
    <div style="display:grid;grid-template-columns:1.45fr 1fr;gap:14px;align-items:stretch;">
      <div class="off-card">
        <div class="off-card-header">
          <div>
            <div class="off-card-title">AI queue clearance prediction</div>
            <div class="off-card-sub">Actual vs AI predicted clearance time</div>
          </div>
          <span class="off-card-sub">Actual &bull; AI predicted</span>
        </div>
        ${renderClearanceChart(evalData?.chart_samples)}
      </div>

      <div class="off-card">
        <div class="off-card-header">
          <div class="off-card-title">Model performance</div>
          <span class="off-card-sub">${evalData?.dataset_source ? escapeHtml(evalData.dataset_source) : 'Held-out evaluation'}</span>
        </div>
        <div class="off-table-wrap">
          <table class="off-table">
            <thead>
              <tr>
                <th>Metric</th>
                <th>Mathematical baseline</th>
                <th>LightGBM</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>MAE</td>
                <td>${baseMetrics?.mae_sec !== undefined ? `${baseMetrics.mae_sec} s` : dash}</td>
                <td><strong>${lgbMetrics?.mae_sec !== undefined ? `${lgbMetrics.mae_sec} s` : dash}</strong></td>
              </tr>
              <tr>
                <td>RMSE</td>
                <td>${baseMetrics?.rmse_sec !== undefined ? `${baseMetrics.rmse_sec} s` : dash}</td>
                <td><strong>${lgbMetrics?.rmse_sec !== undefined ? `${lgbMetrics.rmse_sec} s` : dash}</strong></td>
              </tr>
              <tr>
                <td>R&sup2; score</td>
                <td>${baseMetrics?.r2 !== undefined ? baseMetrics.r2 : dash}</td>
                <td><strong>${lgbMetrics?.r2 !== undefined ? lgbMetrics.r2 : dash}</strong></td>
              </tr>
              <tr>
                <td>Test samples</td>
                <td>${testSamplesCount !== undefined ? testSamplesCount : dash}</td>
                <td><strong>${testSamplesCount !== undefined ? testSamplesCount : dash}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- D. Traffic Simulation Performance (SUMO TraCI Benchmark) -->
    <div class="off-card">
      <div class="off-card-header">
        <div>
          <div class="off-card-title">Traffic simulation benchmark (SUMO TraCI)</div>
          <div class="off-card-sub">Simulated comparison across identical seeds &amp; demand &bull; Real-world signals not connected</div>
        </div>
        <span class="off-badge ${state?.simulationBenchmark ? 'warning' : 'neutral'}">${state?.simulationBenchmark ? 'SUMO Simulation Only' : 'Awaiting Benchmark'}</span>
      </div>
      ${renderSimulationBenchmarkTable(state?.simulationBenchmark)}
    </div>

    <!-- E. Ambulance Mission Performance -->
    <div class="off-card">
      <div class="off-card-header">
        <div>
          <div class="off-card-title">Ambulance mission performance</div>
          <div class="off-card-sub">Response to emergency vs Transport to hospital</div>
        </div>
        <div style="display:flex;gap:12px;font-size:12px;color:var(--off-text-sec);">
          <span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:10px;height:10px;border-radius:2px;background:var(--off-green);display:inline-block;"></span>Response to emergency</span>
          <span style="display:inline-flex;align-items:center;gap:5px;"><span style="width:10px;height:10px;border-radius:2px;background:var(--off-text-sec);display:inline-block;"></span>Transport to hospital</span>
        </div>
      </div>
      ${renderMissionPerformanceChart(completed)}
    </div>

    <!-- E. AI Decision History -->
    <div class="off-card">
      <div class="off-card-header">
        <div>
          <div class="off-card-title">AI decision history</div>
          <div class="off-card-sub">Recommendations only &mdash; not physical traffic signal commands</div>
        </div>
      </div>

      <div class="off-table-wrap">
        <table class="off-table">
          <thead>
            <tr>
              <th>Junction</th>
              <th>Ambulance</th>
              <th>Arrival ETA</th>
              <th>Queue clearance</th>
              <th>Recommendation</th>
            </tr>
          </thead>
          <tbody>
            ${decisions.length
              ? decisions.map((d) => {
                  const rec = String(d.recommendation || '').toUpperCase();
                  const badge = (rec === 'PREPARE' || rec === 'RECOVERING')
                    ? 'success'
                    : (rec === 'HOLD' || rec === 'APPROACHING')
                      ? 'warning'
                      : rec === 'BLOCKED'
                        ? 'critical'
                        : 'neutral';
                  return `
                    <tr data-dec-id="${escapeHtml(d.id)}">
                      <td><strong>${escapeHtml(d.junction)}</strong></td>
                      <td>${escapeHtml(d.ambulance)}</td>
                      <td>${escapeHtml(d.arrivalEta)}</td>
                      <td>${escapeHtml(d.queueClearance || dash)}</td>
                      <td><span class="off-badge ${badge}">${escapeHtml(d.recommendation)}</span></td>
                    </tr>`;
                }).join('')
              : `<tr><td colspan="5" style="text-align:center;color:var(--off-text-sec);padding:20px;">No AI priority recommendations recorded yet.</td></tr>`
            }
          </tbody>
        </table>
      </div>

      <div id="aiDecisionDetail" style="margin-top:10px;">
        ${renderDecisionDetail(decisions)}
      </div>
    </div>
  `;

  root.querySelectorAll('tr[data-dec-id]').forEach((row) => {
    row.addEventListener('click', () => {
      selectedDecisionId = row.dataset.decId;
      const box = document.getElementById('aiDecisionDetail');
      if (box) box.innerHTML = renderDecisionDetail(decisions);
    });
  });
}

function renderClearanceChart(samples) {
  if (!Array.isArray(samples) || !samples.length) {
    return `<div class="off-empty-state" style="padding:36px 16px;">Awaiting trained model evaluation results. Actual vs predicted queue clearance times will appear here after model training and evaluation.</div>`;
  }
  const w = 520;
  const h = 150;
  const maxVal = Math.max(60, ...samples.map((s) => Math.max(s.actual, s.predicted)));
  const stepX = w / Math.max(1, samples.length - 1);
  const toY = (v) => h - 18 - ((v / maxVal) * (h - 32));
  const actPts = samples.map((s, i) => `${(i * stepX).toFixed(1)},${toY(s.actual).toFixed(1)}`).join(' ');
  const predPts = samples.map((s, i) => `${(i * stepX).toFixed(1)},${toY(s.predicted).toFixed(1)}`).join(' ');

  return `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:155px;display:block;">
      <polyline fill="none" stroke="#00875A" stroke-width="2.5" points="${actPts}" />
      <polyline fill="none" stroke="#64748B" stroke-width="2" stroke-dasharray="4,4" points="${predPts}" />
    </svg>
  `;
}

function renderMissionPerformanceChart(completed) {
  const withDurations = completed.filter(
    (m) => typeof m.responseMinutes === 'number' || typeof m.transportMinutes === 'number'
  );
  if (!withDurations.length) {
    return `<div class="off-empty-state" style="padding:26px 16px;">No completed two-stage mission timestamps recorded yet.</div>`;
  }
  const slice = withDurations.slice(0, 6);
  const maxM = Math.max(16, ...slice.map((m) => (m.responseMinutes || 0) + (m.transportMinutes || 0)));

  return `
    <div style="display:grid;grid-template-columns:repeat(${slice.length},minmax(0,1fr));gap:12px;align-items:end;height:130px;padding-top:10px;">
      ${slice.map((m) => {
        const rH = Math.round(((m.responseMinutes || 0) / maxM) * 90);
        const tH = Math.round(((m.transportMinutes || 0) / maxM) * 90);
        return `
          <div style="display:flex;flex-direction:column;align-items:center;gap:4px;">
            <div style="display:flex;align-items:flex-end;gap:4px;height:94px;">
              <div style="width:16px;height:${rH}px;background:var(--off-green);border-radius:3px 3px 0 0;" title="Response: ${m.responseMinutes || 0} min"></div>
              <div style="width:16px;height:${tH}px;background:var(--off-text-sec);border-radius:3px 3px 0 0;" title="Transport: ${m.transportMinutes || 0} min"></div>
            </div>
            <span style="font-size:11px;font-weight:600;color:var(--off-text-sec);">${escapeHtml(m.missionId)}</span>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

function renderDecisionDetail(decisions) {
  if (!decisions.length) return '';
  const item = decisions.find((d) => d.id === selectedDecisionId) || decisions[0];
  return `
    <div style="padding:10px 12px;border:1px solid var(--off-border);border-radius:6px;background:var(--off-panel-subtle);font-size:12.5px;">
      <strong>${escapeHtml(item.junction)} &bull; ${escapeHtml(item.ambulance)}:</strong> ${escapeHtml(item.reason)}
      <div style="font-size:11.5px;color:var(--off-text-sec);margin-top:4px;">
        Timestamp: ${escapeHtml(item.timestamp)} &bull; Model: ${escapeHtml(item.modelVersion)} &bull; Source: ${escapeHtml(item.dataSource)}
      </div>
    </div>
  `;
}

function renderSimulationBenchmarkTable(bench) {
  const s = bench?.summary_by_strategy;
  if (!s) {
    return `<div class="off-empty-state">Run ml/benchmark_sumo_signals.py to populate SUMO signal comparison metrics.</div>`;
  }
  const rows = [
    ['Fixed Time (Baseline)', s.fixed_time],
    ['Reactive Preemption', s.reactive],
    ['Predictive Math', s.predictive_math],
    ['Predictive LightGBM', s.predictive_lgbm],
    ['Adaptive LightGBM (Phase I.1)', s.adaptive_lgbm]
  ];
  return `
    <div class="off-table-wrap">
      <table class="off-table">
        <thead>
          <tr>
            <th>Strategy</th>
            <th>Completed</th>
            <th>Avg Amb Wait (s)</th>
            <th>Avg Amb Journey (s)</th>
            <th>Avg Normal Wait (s)</th>
            <th>Avg Cross-Traffic Delay (s)</th>
            <th>Safety Violations</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map(([label, m]) => `
            <tr>
              <td><strong>${escapeHtml(label)}</strong></td>
              <td>${m?.completed_runs ?? '—'} / ${m?.total_runs ?? '—'}</td>
              <td>${m?.avg_ambulance_junction_wait_sec !== null && m?.avg_ambulance_junction_wait_sec !== undefined ? `${m.avg_ambulance_junction_wait_sec} s` : '—'}</td>
              <td>${m?.avg_ambulance_journey_time_sec !== null && m?.avg_ambulance_journey_time_sec !== undefined ? `${m.avg_ambulance_journey_time_sec} s` : '—'}</td>
              <td>${m?.avg_normal_vehicle_wait_sec !== null && m?.avg_normal_vehicle_wait_sec !== undefined ? `${m.avg_normal_vehicle_wait_sec} s` : '—'}</td>
              <td>${m?.avg_cross_traffic_delay_sec !== null && m?.avg_cross_traffic_delay_sec !== undefined ? `${m.avg_cross_traffic_delay_sec} s` : '—'}</td>
              <td>${m?.total_safety_violations ?? '—'}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
}
