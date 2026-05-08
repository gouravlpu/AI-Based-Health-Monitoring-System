/**
 * Edge-AI Health Monitor - Dashboard (Session-based auth)
 */

const API_BASE = '/api';
let token = localStorage.getItem('token');
let refreshToken = localStorage.getItem('refreshToken');
let charts = {};
let pollInterval;
let currentHours = 24;

const useSessionAuth = window.USE_SESSION_AUTH || !token;

function getFetchOptions(options = {}) {
    const isFormData = options.body instanceof FormData;
    const headers = { ...(isFormData ? {} : { 'Content-Type': 'application/json' }), ...options.headers };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    return { ...options, headers, credentials: 'include' };
}

async function apiRequest(endpoint, options = {}) {
    const url = endpoint.startsWith('http') ? endpoint : `${API_BASE}${endpoint}`;
    let response = await fetch(url, getFetchOptions(options));

    if (response.status === 401 && !useSessionAuth && refreshToken) {
        const refreshed = await refreshAccessToken();
        if (refreshed) return apiRequest(endpoint, options);
    }
    if (response.status === 401 && useSessionAuth) {
        window.location.href = '/login/';
        return response;
    }
    return response;
}

async function refreshAccessToken() {
    try {
        const res = await fetch(`${API_BASE}/auth/refresh/`, getFetchOptions({
            method: 'POST',
            body: JSON.stringify({ refresh: refreshToken }),
        }));
        if (res.ok) {
            const data = await res.json();
            token = data.access;
            localStorage.setItem('token', token);
            return true;
        }
    } catch (e) {}
    return false;
}

function getHoursParam() {
    return `hours=${currentHours}`;
}

// DOM
const demoBtn = document.getElementById('demo-btn');
const addReadingBtn = document.getElementById('add-reading-btn');
const addReadingModal = document.getElementById('add-reading-modal');
const addReadingForm = document.getElementById('add-reading-form');
const closeModalBtn = document.getElementById('close-modal');
const dateRangeSelect = document.getElementById('date-range');
const exportBtn = document.getElementById('export-btn');
const searchInput = document.getElementById('search-readings');
const carePlanForm = document.getElementById('care-plan-form');
const reportAnalysisForm = document.getElementById('report-analysis-form');

addReadingBtn?.addEventListener('click', () => addReadingModal?.classList.add('active'));
closeModalBtn?.addEventListener('click', () => addReadingModal?.classList.remove('active'));
addReadingModal?.addEventListener('click', (e) => {
    if (e.target === addReadingModal) addReadingModal.classList.remove('active');
});

dateRangeSelect?.addEventListener('change', (e) => {
    currentHours = parseInt(e.target.value);
    loadDashboard();
});

exportBtn?.addEventListener('click', async () => {
    try {
        const res = await apiRequest(`/readings/export/?${getHoursParam()}`);
        const blob = await res.blob();
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `health_readings_${new Date().toISOString().slice(0, 10)}.csv`;
        a.click();
        URL.revokeObjectURL(a.href);
    } catch (e) {
        alert('Export failed. Try again.');
    }
});

searchInput?.addEventListener('input', () => {
    filterReadingsTable(searchInput.value.trim());
});

carePlanForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('care-plan-error');
    const resultEl = document.getElementById('care-plan-result');
    const btn = document.getElementById('care-plan-btn');
    if (!errEl || !resultEl || !btn) return;

    errEl.textContent = '';
    resultEl.innerHTML = '<p class="loading">Generating care plan...</p>';
    btn.disabled = true;

    try {
        const symptoms = (document.getElementById('care-symptoms')?.value || '').trim();
        const ageRaw = (document.getElementById('care-age')?.value || '').trim();
        const chronicRaw = (document.getElementById('care-chronic')?.value || '').trim();
        const allergyRaw = (document.getElementById('care-allergies')?.value || '').trim();

        const payload = {
            symptoms,
            age: ageRaw ? parseInt(ageRaw, 10) : null,
            chronic_conditions: chronicRaw ? chronicRaw.split(',').map((v) => v.trim()).filter(Boolean) : [],
            allergies: allergyRaw ? allergyRaw.split(',').map((v) => v.trim()).filter(Boolean) : [],
        };

        const res = await apiRequest('/care-plan/', { method: 'POST', body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Unable to generate plan');
        renderCarePlan(data);
    } catch (err) {
        errEl.textContent = err.message || 'Unable to generate plan';
        resultEl.innerHTML = '<p class="loading">Enter symptoms to generate care guidance.</p>';
    } finally {
        btn.disabled = false;
    }
});

reportAnalysisForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('report-analysis-error');
    const resultEl = document.getElementById('report-analysis-result');
    const btn = document.getElementById('report-analysis-btn');
    const typeEl = document.getElementById('report-type');
    const fileEl = document.getElementById('report-file');
    if (!errEl || !resultEl || !btn || !typeEl || !fileEl) return;

    errEl.textContent = '';
    resultEl.innerHTML = '<p class="loading">Analyzing report...</p>';
    btn.disabled = true;
    try {
        const file = fileEl.files?.[0];
        if (!file) throw new Error('Please choose a report file.');

        const formData = new FormData();
        formData.append('report_type', typeEl.value || 'blood');
        formData.append('report_file', file);

        const res = await apiRequest('/reports/analyze/', { method: 'POST', body: formData });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Report analysis failed');
        renderReportAnalysis(data);
    } catch (err) {
        errEl.textContent = err.message || 'Report analysis failed';
        resultEl.innerHTML = '<p class="loading">Upload a report to get AI analysis and guidance.</p>';
    } finally {
        btn.disabled = false;
    }
});

addReadingForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('form-error');
    errEl.textContent = '';
    const data = {
        heart_rate: parseFloat(addReadingForm.heart_rate.value),
        blood_pressure_systolic: parseInt(addReadingForm.blood_pressure_systolic.value),
        blood_pressure_diastolic: parseInt(addReadingForm.blood_pressure_diastolic.value),
        oxygen_saturation: parseFloat(addReadingForm.oxygen_saturation.value),
        body_temperature: parseFloat(addReadingForm.body_temperature.value),
        respiratory_rate: parseFloat(addReadingForm.respiratory_rate.value),
    };
    try {
        const res = await apiRequest('/readings/', { method: 'POST', body: JSON.stringify(data) });
        const text = await res.text();
        let reading;
        try { reading = text ? JSON.parse(text) : {}; } catch { throw new Error('Request failed'); }
        if (!res.ok) throw new Error(reading.detail || reading.error || 'Failed to add reading');
        addReadingModal.classList.remove('active');
        loadDashboard();
    } catch (err) {
        errEl.textContent = err.message;
    }
});

demoBtn?.addEventListener('click', async () => {
    demoBtn.disabled = true;
    try {
        await apiRequest('/readings/demo/?count=30&anomaly_chance=0.25');
        loadDashboard();
    } finally {
        demoBtn.disabled = false;
    }
});

async function loadDashboard() {
    await Promise.all([
        loadStats(),
        loadReadings(),
        loadAlerts(),
        loadInsights(),
    ]);
    updateCharts();
    const lu = document.getElementById('last-updated');
    if (lu) lu.textContent = `Last updated: ${new Date().toLocaleTimeString()}`;
}

async function loadStats() {
    const res = await apiRequest(`/dashboard/stats/?${getHoursParam()}`);
    const data = await res.json();
    if (!res.ok) return;
    const el = (id) => document.getElementById(id);
    if (el('stat-readings')) el('stat-readings').textContent = data.total_readings;
    if (el('stat-anomalies')) el('stat-anomalies').textContent = data.anomaly_count;
    if (el('stat-alerts')) el('stat-alerts').textContent = data.unacknowledged_alerts;
    if (el('stat-rate')) el('stat-rate').textContent = `${data.anomaly_rate}%`;
    if (el('health-score')) {
        el('health-score').textContent = data.health_score ?? '--';
        const fill = el('health-score-fill');
        if (fill) fill.style.width = `${Math.min(100, data.health_score || 0)}%`;
    }
    renderVitalStatusCards(data.averages);
}

function getVitalStatus(val, min, max) {
    if (val == null) return { status: 'unknown', label: '--' };
    if (val >= min && val <= max) return { status: 'normal', label: val.toFixed(1) };
    if (val < min * 0.9 || val > max * 1.1) return { status: 'alert', label: val.toFixed(1) };
    return { status: 'warning', label: val.toFixed(1) };
}

function renderVitalStatusCards(averages) {
    const container = document.getElementById('vital-status-cards');
    if (!container || !averages) return;
    const vitals = [
        { key: 'avg_heart_rate', name: 'Heart Rate', val: averages.avg_heart_rate, min: 60, max: 100, unit: ' BPM' },
        { key: 'avg_oxygen', name: 'SpO2', val: averages.avg_oxygen, min: 95, max: 100, unit: '%' },
        { key: 'avg_temp', name: 'Temp', val: averages.avg_temp, min: 36.1, max: 37.2, unit: '°C' },
        { key: 'avg_systolic', name: 'BP Sys', val: averages.avg_systolic, min: 90, max: 120, unit: '' },
        { key: 'avg_diastolic', name: 'BP Dia', val: averages.avg_diastolic, min: 60, max: 80, unit: '' },
    ];
    container.innerHTML = vitals.map((v) => {
        const { status, label } = getVitalStatus(v.val, v.min, v.max);
        return `<div class="vital-status-card ${status}"><span class="vital-name">${v.name}</span> <span class="vital-value">${label}${v.unit}</span></div>`;
    }).join('');
}

async function loadReadings() {
    const res = await apiRequest(`/readings/?${getHoursParam()}`);
    const readings = await res.json();
    if (!res.ok) return readings;
    window.readings = readings;
    window.allReadings = readings;
    renderReadingsTable(readings);
    return readings;
}

function filterReadingsTable(query) {
    const readings = window.allReadings || [];
    if (!query) {
        renderReadingsTable(readings);
        return;
    }
    const q = query.toLowerCase();
    const filtered = readings.filter((r) => {
        const str = `${r.heart_rate} ${r.oxygen_saturation} ${r.body_temperature} ${r.blood_pressure_systolic} ${r.blood_pressure_diastolic} ${r.timestamp} ${r.is_anomaly ? 'anomaly' : 'normal'}`.toLowerCase();
        return str.includes(q);
    });
    renderReadingsTable(filtered);
}

async function loadInsights() {
    const container = document.getElementById('insights-content');
    if (!container) return;
    container.innerHTML = '<p class="loading">Loading insights...</p>';
    const res = await apiRequest(`/insights/?${getHoursParam()}`);
    const data = await res.json();
    if (!res.ok) {
        container.innerHTML = '<p class="loading">Unable to load insights.</p>';
        return;
    }
    let html = '';
    if (data.insights?.length) {
        html += '<ul>' + data.insights.map((i) => `<li>${escapeHtml(i)}</li>`).join('') + '</ul>';
    }
    if (data.recommendations?.length) {
        html += '<div class="insights-recommendations"><h4>Recommendations</h4><ul>' + data.recommendations.map((r) => `<li>${escapeHtml(r)}</li>`).join('') + '</ul></div>';
    }
    container.innerHTML = html || '<p>Add more readings for personalized insights.</p>';
}

function renderReadingsTable(readings) {
    const tbody = document.getElementById('readings-tbody');
    if (!tbody) return;
    tbody.innerHTML = '';
    if (!readings || readings.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No readings yet. Add a reading or generate demo data.</td></tr>';
        return;
    }
    readings.slice(0, 30).forEach((r) => {
        const tr = document.createElement('tr');
        const dateStr = new Date(r.timestamp).toLocaleString();
        tr.innerHTML = `<td>${dateStr}</td><td>${r.heart_rate}</td><td>${r.blood_pressure_systolic}/${r.blood_pressure_diastolic}</td><td>${r.oxygen_saturation}</td><td>${r.body_temperature}</td><td><span class="badge ${r.is_anomaly ? 'badge-anomaly' : 'badge-normal'}">${r.is_anomaly ? 'Anomaly' : 'Normal'}</span></td>`;
        tbody.appendChild(tr);
    });
}

async function loadAlerts() {
    const res = await apiRequest(`/alerts/?${getHoursParam()}`);
    const alerts = await res.json();
    if (!res.ok) return;
    renderAlerts(alerts);
}

function renderAlerts(alerts) {
    const list = document.getElementById('alerts-list');
    if (!list) return;
    list.innerHTML = '';
    const hoursLabel = currentHours <= 24 ? '24 hours' : currentHours <= 168 ? '7 days' : '30 days';
    if (!alerts || alerts.length === 0) {
        list.innerHTML = `<div class="empty-state">No anomaly alerts in the last ${hoursLabel}.</div>`;
        return;
    }
    alerts.forEach((alert) => {
        const div = document.createElement('div');
        div.className = `alert-item ${alert.severity}`;
        div.innerHTML = `<div class="alert-content"><div class="alert-message">${escapeHtml(alert.message)}</div><div class="alert-time">${new Date(alert.timestamp).toLocaleString()}</div></div><div class="alert-actions">${!alert.acknowledged ? `<button class="btn btn-secondary" onclick="ackAlert(${alert.id})">Ack</button>` : '<span class="badge badge-normal">Acknowledged</span>'}</div>`;
        list.appendChild(div);
    });
}

async function ackAlert(id) {
    await apiRequest(`/alerts/${id}/acknowledge/`, { method: 'POST' });
    loadAlerts();
    loadStats();
}
window.ackAlert = ackAlert;

function escapeHtml(text) {
    const d = document.createElement('div');
    d.textContent = text;
    return d.innerHTML;
}

function renderCarePlan(data) {
    const resultEl = document.getElementById('care-plan-result');
    if (!resultEl) return;

    const plan = data?.care_plan || {};
    const conditions = plan?.possible_conditions || [];
    const redFlags = plan?.red_flags || [];
    const cautionNotes = plan?.caution_notes || [];

    let html = '';

    if (conditions.length) {
        html += conditions.map((c) => {
            const meds = (c.medications || []).map((m) => `<li>${escapeHtml(m)}</li>`).join('');
            const eat = (c.diet_to_eat || []).map((m) => `<li>${escapeHtml(m)}</li>`).join('');
            const avoid = (c.diet_to_avoid || []).map((m) => `<li>${escapeHtml(m)}</li>`).join('');
            const exercise = (c.exercise_plan || []).map((m) => `<li>${escapeHtml(m)}</li>`).join('');
            const matches = (c.matched_symptoms || []).length
                ? `<p><strong>Matched symptoms:</strong> ${escapeHtml(c.matched_symptoms.join(', '))}</p>`
                : '';
            return `
                <div class="care-plan-card">
                    <h4>${escapeHtml(c.condition)} <span class="badge badge-normal">${escapeHtml(String(c.confidence))}% match</span></h4>
                    ${matches}
                    <div class="care-plan-grid">
                        <div><strong>Medication guidance</strong><ul>${meds}</ul></div>
                        <div><strong>What to eat</strong><ul>${eat}</ul></div>
                        <div><strong>What to avoid</strong><ul>${avoid}</ul></div>
                        <div><strong>Physical activity</strong><ul>${exercise}</ul></div>
                    </div>
                </div>
            `;
        }).join('');
    }

    if (redFlags.length) {
        html += `<div class="care-plan-warn"><h4>Emergency red flags</h4><ul>${redFlags.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ul></div>`;
    }
    if (cautionNotes.length) {
        html += `<div class="care-plan-warn"><h4>Important cautions</h4><ul>${cautionNotes.map((r) => `<li>${escapeHtml(r)}</li>`).join('')}</ul></div>`;
    }
    if (data?.disclaimer) {
        html += `<p class="care-plan-disclaimer">${escapeHtml(data.disclaimer)}</p>`;
    }

    resultEl.innerHTML = html || '<p class="loading">No care plan available.</p>';
}

function renderReportAnalysis(data) {
    const resultEl = document.getElementById('report-analysis-result');
    if (!resultEl) return;
    const analysis = data?.analysis || {};
    const toList = (arr) => (arr || []).map((x) => `<li>${escapeHtml(String(x))}</li>`).join('');

    let html = `
        <div class="care-plan-card">
            <h4>${escapeHtml(data.report_type || 'report')} analysis for ${escapeHtml(data.file_name || 'file')}</h4>
            <div class="care-plan-grid">
                <div><strong>Findings</strong><ul>${toList(analysis.findings)}</ul></div>
                <div><strong>Possible conditions</strong><ul>${toList(analysis.possible_conditions)}</ul></div>
                <div><strong>Medication guidance</strong><ul>${toList(analysis.medication_guidance)}</ul></div>
                <div><strong>What to eat</strong><ul>${toList(analysis.diet_to_eat)}</ul></div>
                <div><strong>What to avoid</strong><ul>${toList(analysis.diet_to_avoid)}</ul></div>
                <div><strong>Physical activity</strong><ul>${toList(analysis.exercise_plan)}</ul></div>
            </div>
        </div>
    `;

    if (analysis.recommendations?.length) {
        html += `<div class="care-plan-warn"><h4>Additional recommendations</h4><ul>${toList(analysis.recommendations)}</ul></div>`;
    }
    if (analysis.disclaimer) {
        html += `<p class="care-plan-disclaimer">${escapeHtml(analysis.disclaimer)}</p>`;
    }
    resultEl.innerHTML = html;
}

const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false } },
    scales: {
        x: { grid: { color: 'rgba(148,163,184,0.08)' }, ticks: { color: '#94a3b8', maxTicksLimit: 6 } },
        y: { grid: { color: 'rgba(148,163,184,0.08)' }, ticks: { color: '#94a3b8' } },
    },
};

function updateCharts() {
    const readings = window.readings || [];
    const labels = readings.slice().reverse().map((r) => new Date(r.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
    [
        { key: 'heart_rate', id: 'heart-rate-chart', color: '#00d9a5' },
        { key: 'oxygen_saturation', id: 'oxygen-chart', color: '#3b82f6' },
        { key: 'body_temperature', id: 'temp-chart', color: '#f59e0b' },
        { key: 'respiratory_rate', id: 'respiratory-chart', color: '#8b5cf6' },
    ].forEach(({ key, id, color }) => {
        const data = readings.slice().reverse().map((r) => r[key]);
        const anomalyIndices = readings.slice().reverse().map((r, i) => (r.is_anomaly ? i : null)).filter((i) => i !== null);
        if (charts[id]) charts[id].destroy();
        const ctx = document.getElementById(id);
        if (ctx) charts[id] = new Chart(ctx, { type: 'line', data: { labels, datasets: [{ label: key, data, borderColor: color, backgroundColor: `${color}20`, fill: true, tension: 0.3, pointRadius: readings.length < 30 ? 3 : 0, pointBackgroundColor: (c) => anomalyIndices.includes(c.dataIndex) ? '#ff6b6b' : color }] }, options: chartOptions });
    });
    const bpCtx = document.getElementById('bp-chart');
    if (bpCtx && readings.length > 0) {
        if (charts['bp-chart']) charts['bp-chart'].destroy();
        charts['bp-chart'] = new Chart(bpCtx, { type: 'line', data: { labels, datasets: [{ label: 'Systolic', data: readings.slice().reverse().map((r) => r.blood_pressure_systolic), borderColor: '#ec4899', fill: false, tension: 0.3 }, { label: 'Diastolic', data: readings.slice().reverse().map((r) => r.blood_pressure_diastolic), borderColor: '#8b5cf6', fill: false, tension: 0.3 }] }, options: { ...chartOptions, plugins: { legend: { display: true } } } });
    }
}

if (pollInterval) clearInterval(pollInterval);
pollInterval = setInterval(loadDashboard, 15000);
loadDashboard();
