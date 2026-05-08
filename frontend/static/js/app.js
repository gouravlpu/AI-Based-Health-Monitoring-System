/**
 * Edge-AI Health Monitor - Frontend Application
 * Real-Time Health Anomaly Detection Dashboard
 */

const API_BASE = '/api';
let token = localStorage.getItem('token');
let refreshToken = localStorage.getItem('refreshToken');
let charts = {};
let pollInterval;

// DOM Elements
const authScreen = document.getElementById('auth-screen');
const dashboardScreen = document.getElementById('dashboard-screen');
const loginForm = document.getElementById('login-form');
const registerForm = document.getElementById('register-form');
const authTabs = document.querySelectorAll('.auth-tab');
const logoutBtn = document.getElementById('logout-btn');
const demoBtn = document.getElementById('demo-btn');
const addReadingBtn = document.getElementById('add-reading-btn');
const addReadingModal = document.getElementById('add-reading-modal');
const addReadingForm = document.getElementById('add-reading-form');
const closeModalBtn = document.getElementById('close-modal');

// API Helpers
async function apiRequest(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const headers = {
        'Content-Type': 'application/json',
        ...options.headers,
    };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    let response = await fetch(url, { ...options, headers });

    if (response.status === 401 && refreshToken) {
        const refreshed = await refreshAccessToken();
        if (refreshed) {
            return apiRequest(endpoint, options);
        }
    }

    return response;
}

async function refreshAccessToken() {
    try {
        const res = await fetch(`${API_BASE}/auth/refresh/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ refresh: refreshToken }),
        });
        if (res.ok) {
            const data = await res.json();
            token = data.access;
            localStorage.setItem('token', token);
            return true;
        }
    } catch (e) {}
    logout();
    return false;
}

function logout() {
    token = null;
    refreshToken = null;
    localStorage.removeItem('token');
    localStorage.removeItem('refreshToken');
    localStorage.removeItem('username');
    if (pollInterval) clearInterval(pollInterval);
    window.location.href = '/';
}

// Auth
async function login(username, password) {
    const res = await fetch(`${API_BASE}/auth/login/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || data.error || 'Login failed');
    token = data.access;
    refreshToken = data.refresh;
    localStorage.setItem('token', token);
    localStorage.setItem('refreshToken', refreshToken);
    return data.user;
}

async function register(username, password, email = '') {
    const res = await fetch(`${API_BASE}/auth/register/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, email }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Registration failed');
    return data;
}

function showScreen(name) {
    authScreen.classList.remove('active');
    dashboardScreen.classList.remove('active');
    if (name === 'auth') {
        authScreen.classList.add('active');
    } else {
        dashboardScreen.classList.add('active');
        document.getElementById('user-name').textContent = localStorage.getItem('username') || 'User';
        window.scrollTo(0, 0);
        loadDashboard();
    }
}

// Auth Forms
authTabs.forEach((tab) => {
    tab.addEventListener('click', () => {
        authTabs.forEach((t) => t.classList.remove('active'));
        tab.classList.add('active');
        loginForm.classList.toggle('hidden', tab.dataset.tab !== 'login');
        registerForm.classList.toggle('hidden', tab.dataset.tab !== 'register');
        document.getElementById('auth-error').textContent = '';
        document.getElementById('register-error').textContent = '';
    });
});

loginForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('auth-error');
    errEl.textContent = '';
    const username = loginForm.username.value.trim();
    try {
        const user = await login(username, loginForm.password.value);
        localStorage.setItem('username', user?.username || username);
        window.location.href = '/dashboard/';
    } catch (err) {
        errEl.textContent = err.message;
    }
});

registerForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const errEl = document.getElementById('register-error');
    errEl.textContent = '';
    try {
        await register(
            registerForm.username.value.trim(),
            registerForm.password.value,
            registerForm.email.value.trim()
        );
        errEl.textContent = 'Account created! Sign in above.';
    } catch (err) {
        errEl.textContent = err.message;
    }
});

logoutBtn.addEventListener('click', logout);

// Modal
addReadingBtn.addEventListener('click', () => addReadingModal.classList.add('active'));
closeModalBtn.addEventListener('click', () => addReadingModal.classList.remove('active'));
addReadingModal.addEventListener('click', (e) => {
    if (e.target === addReadingModal) addReadingModal.classList.remove('active');
});

// Add Reading Form
addReadingForm.addEventListener('submit', async (e) => {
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
        const res = await apiRequest('/readings/', {
            method: 'POST',
            body: JSON.stringify(data),
        });
        const text = await res.text();
        let reading;
        try {
            reading = text ? JSON.parse(text) : {};
        } catch {
            throw new Error(res.ok ? 'Invalid response from server' : `Request failed (${res.status}). Try logging in again.`);
        }
        if (!res.ok) throw new Error(reading.detail || reading.error || 'Failed to add reading');
        addReadingModal.classList.remove('active');
        loadDashboard();
    } catch (err) {
        errEl.textContent = err.message;
    }
});

// Demo Data
demoBtn.addEventListener('click', async () => {
    demoBtn.disabled = true;
    try {
        await apiRequest('/readings/demo/?count=30&anomaly_chance=0.25');
        loadDashboard();
    } finally {
        demoBtn.disabled = false;
    }
});

// Dashboard Data
async function loadDashboard() {
    await Promise.all([
        loadStats(),
        loadReadings(),
        loadAlerts(),
    ]);
    updateCharts();
}

async function loadStats() {
    const res = await apiRequest('/dashboard/stats/');
    const data = await res.json();
    if (!res.ok) return;
    document.getElementById('stat-readings').textContent = data.total_readings;
    document.getElementById('stat-anomalies').textContent = data.anomaly_count;
    document.getElementById('stat-alerts').textContent = data.unacknowledged_alerts;
    document.getElementById('stat-rate').textContent = `${data.anomaly_rate}%`;
}

async function loadReadings() {
    const res = await apiRequest('/readings/?hours=24');
    const readings = await res.json();
    if (!res.ok) return readings;
    window.readings = readings;
    renderReadingsTable(readings);
    return readings;
}

async function loadAlerts() {
    const res = await apiRequest('/alerts/?hours=24');
    const alerts = await res.json();
    if (!res.ok) return;
    renderAlerts(alerts);
}

function renderReadingsTable(readings) {
    const tbody = document.getElementById('readings-tbody');
    tbody.innerHTML = '';
    if (!readings || readings.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-state">No readings yet. Add a reading or generate demo data.</td></tr>';
        return;
    }
    readings.slice(0, 20).forEach((r) => {
        const time = new Date(r.timestamp).toLocaleTimeString();
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>${time}</td>
            <td>${r.heart_rate}</td>
            <td>${r.blood_pressure_systolic}/${r.blood_pressure_diastolic}</td>
            <td>${r.oxygen_saturation}</td>
            <td>${r.body_temperature}</td>
            <td><span class="badge ${r.is_anomaly ? 'badge-anomaly' : 'badge-normal'}">${r.is_anomaly ? 'Anomaly' : 'Normal'}</span></td>
        `;
        tbody.appendChild(tr);
    });
}

function renderAlerts(alerts) {
    const list = document.getElementById('alerts-list');
    list.innerHTML = '';
    if (!alerts || alerts.length === 0) {
        list.innerHTML = '<div class="empty-state">No anomaly alerts in the last 24 hours.</div>';
        return;
    }
    alerts.forEach((alert) => {
        const div = document.createElement('div');
        div.className = `alert-item ${alert.severity}`;
        div.innerHTML = `
            <div class="alert-content">
                <div class="alert-message">${escapeHtml(alert.message)}</div>
                <div class="alert-time">${new Date(alert.timestamp).toLocaleString()}</div>
            </div>
            <div class="alert-actions">
                ${!alert.acknowledged ? `<button class="btn btn-secondary" onclick="ackAlert(${alert.id})">Ack</button>` : '<span class="badge badge-normal">Acknowledged</span>'}
            </div>
        `;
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
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Charts
const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
        legend: { display: false },
    },
    scales: {
        x: {
            grid: { color: 'rgba(148, 163, 184, 0.08)' },
            ticks: { color: '#94a3b8', maxTicksLimit: 6 },
        },
        y: {
            grid: { color: 'rgba(148, 163, 184, 0.08)' },
            ticks: { color: '#94a3b8' },
        },
    },
};

function updateCharts() {
    const readings = window.readings || [];
    const labels = readings
        .slice()
        .reverse()
        .map((r) => new Date(r.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));

    const datasets = [
        { key: 'heart_rate', id: 'heart-rate-chart', label: 'Heart Rate', color: '#00d9a5' },
        { key: 'oxygen_saturation', id: 'oxygen-chart', label: 'SpO2', color: '#3b82f6' },
        { key: 'body_temperature', id: 'temp-chart', label: 'Temp', color: '#f59e0b' },
    ];

    datasets.forEach(({ key, id, label, color }) => {
        const data = readings.slice().reverse().map((r) => r[key]);
        const anomalyIndices = readings
            .slice()
            .reverse()
            .map((r, i) => (r.is_anomaly ? i : null))
            .filter((i) => i !== null);

        if (charts[id]) charts[id].destroy();

        const ctx = document.getElementById(id);
        if (!ctx) return;

        charts[id] = new Chart(ctx, {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label,
                        data,
                        borderColor: color,
                        backgroundColor: `${color}20`,
                        fill: true,
                        tension: 0.3,
                        pointRadius: readings.length < 30 ? 3 : 0,
                        pointBackgroundColor: (ctx) =>
                            anomalyIndices.includes(ctx.dataIndex) ? '#ff6b6b' : color,
                    },
                ],
            },
            options: chartOptions,
        });
    });

    // Blood Pressure (combined)
    const bpCtx = document.getElementById('bp-chart');
    if (bpCtx && readings.length > 0) {
        if (charts['bp-chart']) charts['bp-chart'].destroy();
        const sys = readings.slice().reverse().map((r) => r.blood_pressure_systolic);
        const dia = readings.slice().reverse().map((r) => r.blood_pressure_diastolic);
        charts['bp-chart'] = new Chart(bpCtx, {
            type: 'line',
            data: {
                labels,
                datasets: [
                    { label: 'Systolic', data: sys, borderColor: '#ec4899', fill: false, tension: 0.3 },
                    { label: 'Diastolic', data: dia, borderColor: '#8b5cf6', fill: false, tension: 0.3 },
                ],
            },
            options: { ...chartOptions, plugins: { legend: { display: true } } },
        });
    }
}

// Poll for updates
function startPolling() {
    if (pollInterval) clearInterval(pollInterval);
    pollInterval = setInterval(loadDashboard, 15000);
}

// Init - page-based routing
const onDashboard = window.location.pathname === '/' ? false : window.location.pathname.startsWith('/dashboard');
if (onDashboard) {
    if (token) {
        showScreen('dashboard');
        startPolling();
    } else {
        window.location.href = '/';
    }
} else {
    if (token) {
        window.location.href = '/dashboard/';
    } else {
        showScreen('auth');
    }
}
