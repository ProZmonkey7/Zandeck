const _obState = {
    step: 1,
    preview: false,
    templateId: 'everyday_media',
    theme: 'espresso',
    origTheme: 'espresso',
    opacity: 100,
    origOpacity: 100,
    autoChecked: false,
};

function _ensureOnboardingModal() {
    let m = document.getElementById('onboarding-modal');
    if (m) return m;
    m = document.createElement('div');
    m.id = 'onboarding-modal';
    m.className = 'modal-overlay';
    m.innerHTML = `
        <div class="modal-box" style="max-width:560px; width:94%; padding:24px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
                <div>
                    <div style="font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.08em; color:var(--accent);">Welcome to Zandeck</div>
                    <h2 id="ob-step-title" style="margin:3px 0 0 0; font-size:20px;">Connect Your Macropad</h2>
                </div>
                <div style="display:flex; align-items:center; gap:6px;" id="ob-step-dots"></div>
            </div>
            <p id="ob-step-desc" style="margin:0 0 16px 0; font-size:13px; color:var(--muted); line-height:1.5;"></p>
            <div id="ob-step-body" style="min-height:220px;"></div>
            <div style="display:flex; justify-content:space-between; align-items:center; margin-top:20px; padding-top:14px; border-top:1px solid var(--border);">
                <button type="button" class="btn-accent" id="ob-skip-btn" onclick="closeOnboardingWizard(true)">Skip</button>
                <div style="display:flex; gap:8px;">
                    <button type="button" class="btn-accent" id="ob-back-btn" onclick="stepOnboardingWizard(-1)">Back</button>
                    <button type="button" class="btn-primary" id="ob-next-btn" onclick="stepOnboardingWizard(1)">Next &rarr;</button>
                </div>
            </div>
        </div>
    `;
    document.body.appendChild(m);
    return m;
}

function _renderOnboardingStep() {
    const titleEl = document.getElementById('ob-step-title');
    const descEl = document.getElementById('ob-step-desc');
    const bodyEl = document.getElementById('ob-step-body');
    const dotsEl = document.getElementById('ob-step-dots');
    const backBtn = document.getElementById('ob-back-btn');
    const nextBtn = document.getElementById('ob-next-btn');
    const skipBtn = document.getElementById('ob-skip-btn');
    if (!bodyEl) return;

    if (dotsEl) {
        dotsEl.innerHTML = [1, 2, 3].map(n =>
            `<span style="width:${n === _obState.step ? 22 : 8}px; height:8px; border-radius:999px; transition:0.2s; background:${n <= _obState.step ? 'var(--accent)' : 'var(--border)'};"></span>`
        ).join('');
    }
    if (backBtn) backBtn.style.display = _obState.step > 1 ? 'inline-flex' : 'none';
    if (nextBtn) nextBtn.textContent = _obState.step === 3 ? 'Finish Setup' : 'Next →';
    if (skipBtn) skipBtn.textContent = _obState.preview ? 'Cancel' : 'Skip Setup';

    if (_obState.step === 1) {
        titleEl.textContent = 'Connect Your Macropad';
        descEl.textContent = 'Plug in your pad over USB, or keep going in Simulator mode and connect hardware later.';
        const connDev = (devicesState.devices || []).find(d => d.connected);
        const activeDev = (devicesState.devices || []).find(d => d.is_active) || (devicesState.devices || [])[0] || {};
        const curModel = activeDev.model || 'rp2040-zero';
        const curGrid = `${activeDev.grid_cols || appSettings.grid_cols || 5}x${activeDev.grid_rows || appSettings.grid_rows || 3}`;
        bodyEl.innerHTML = `
            <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; padding:12px 14px; border-radius:10px; background:var(--bg); border:1px solid ${connDev ? 'rgba(74,222,128,0.45)' : 'var(--border)'}; margin-bottom:14px;">
                <div style="display:flex; align-items:center; gap:10px;">
                    <span style="width:10px; height:10px; border-radius:50%; background:${connDev ? '#4ade80' : '#94a3b8'};"></span>
                    <div>
                        <div style="font-size:13px; font-weight:700;">${connDev ? _escDevHtml(connDev.name) + ' Connected' : 'No Pad Detected Yet'}</div>
                        <div style="font-size:11.5px; color:var(--muted);">${connDev ? _escDevHtml(connDev.model_name) : 'You can still configure layouts in Simulator mode right now.'}</div>
                    </div>
                </div>
                <button type="button" class="btn-accent" style="padding:6px 10px; font-size:12px;" onclick="refreshDevicesList().then(() => _renderOnboardingStep())">Check USB</button>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px;">
                <div>
                    <label class="input-label">Hardware Board</label>
                    <select id="ob-model-sel">
                        <option value="rp2040-zero" ${curModel === 'rp2040-zero' ? 'selected' : ''}>RP2040-Zero (3.5")</option>
                        <option value="esp32-wroom" ${curModel === 'esp32-wroom' ? 'selected' : ''}>ESP32-WROOM-32 (3.5")</option>
                        <option value="esp32-s3" ${curModel === 'esp32-s3' ? 'selected' : ''}>ESP32-S3 (3.5")</option>
                        <option value="guition-43" ${curModel === 'guition-43' ? 'selected' : ''}>Guition 4.3" IPS</option>
                        <option value="esp32-cyd-28" ${curModel === 'esp32-cyd-28' ? 'selected' : ''}>ESP32 CYD 2.8"</option>
                    </select>
                </div>
                <div>
                    <label class="input-label">Key Grid Size</label>
                    <select id="ob-grid-sel">
                        <option value="3x2" ${curGrid === '3x2' ? 'selected' : ''}>3 × 2 (6 keys)</option>
                        <option value="4x3" ${curGrid === '4x3' ? 'selected' : ''}>4 × 3 (12 keys)</option>
                        <option value="5x3" ${curGrid === '5x3' ? 'selected' : ''}>5 × 3 (15 keys)</option>
                        <option value="6x4" ${curGrid === '6x4' ? 'selected' : ''}>6 × 4 (24 keys)</option>
                    </select>
                </div>
            </div>
        `;
    } else if (_obState.step === 2) {
        titleEl.textContent = 'Pick a Starter Layout';
        descEl.textContent = 'Choose a ready-made page to start with. This adds a new page without overwriting any existing layouts.';
        const opts = [
            ...CORE_EXAMPLE_LAYOUTS,
            { id: 'none', name: 'Keep Current / Start Blank', desc: 'Skip adding a starter page and build your own from scratch' }
        ];
        bodyEl.innerHTML = `<div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:8px;">` +
            opts.map(o => {
                const sel = _obState.templateId === o.id;
                return `<button type="button" onclick="_obState.templateId='${o.id}'; _renderOnboardingStep();" style="text-align:left; padding:10px 12px; border-radius:9px; cursor:pointer; background:var(--bg); border:1.5px solid ${sel ? 'var(--accent)' : 'var(--border)'}; color:var(--text);">
                    <div style="font-size:12.5px; font-weight:700; margin-bottom:3px;">${_escDevHtml(o.name)}</div>
                    <div style="font-size:11px; color:var(--muted); line-height:1.35;">${_escDevHtml(o.desc)}</div>
                </button>`;
            }).join('') + `</div>`;
    } else {
        titleEl.textContent = 'Choose Your Look';
        descEl.textContent = 'Pick a color theme and button opacity. You can change these anytime from the Deck toolbar.';
        const themeKeys = ['espresso', 'ocean', 'cyber', 'forest', 'violet', 'nord', 'mono', 'light'];
        bodyEl.innerHTML = `
            <div style="display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:8px; margin-bottom:16px;">
                ${themeKeys.map(k => {
                    const th = THEMES[k];
                    if (!th) return '';
                    const sel = _obState.theme === k;
                    return `<button type="button" onclick="pickOnboardingTheme('${k}')" style="padding:10px 8px; border-radius:9px; cursor:pointer; background:${th.panel}; border:2px solid ${sel ? th.accent : th.border}; color:${th.text}; display:flex; flex-direction:column; align-items:center; gap:6px;">
                        <span style="width:22px; height:22px; border-radius:50%; background:${th.accent}; border:2px solid ${th.surface};"></span>
                        <span style="font-size:11.5px; font-weight:700; text-transform:capitalize;">${k}</span>
                    </button>`;
                }).join('')}
            </div>
            <div style="padding:12px 14px; border-radius:9px; background:var(--bg); border:1px solid var(--border);">
                <div style="display:flex; justify-content:space-between; font-size:12px; font-weight:600; margin-bottom:6px;">
                    <span>Glass Button Opacity</span>
                    <span id="ob-opacity-val">${_obState.opacity}%</span>
                </div>
                <input type="range" min="15" max="100" value="${_obState.opacity}" style="width:100%;" oninput="_obState.opacity=Number(this.value); document.getElementById('ob-opacity-val').textContent=this.value+'%'; applySettings({button_opacity: _obState.opacity});">
            </div>
        `;
    }
}

window.pickOnboardingTheme = function(themeKey) {
    _obState.theme = themeKey;
    applySettings({ theme: themeKey });
    _renderOnboardingStep();
};

window.openOnboardingWizard = function(isPreview = false) {
    _obState.step = 1;
    _obState.preview = Boolean(isPreview);
    _obState.templateId = isPreview ? 'none' : 'everyday_media';
    _obState.theme = appSettings.theme || 'espresso';
    _obState.origTheme = _obState.theme;
    _obState.opacity = Number(appSettings.button_opacity ?? 100);
    _obState.origOpacity = _obState.opacity;
    const m = _ensureOnboardingModal();
    _renderOnboardingStep();
    m.style.display = 'flex';
};

window.closeOnboardingWizard = function(cancelled = false) {
    const m = document.getElementById('onboarding-modal');
    if (m) m.style.display = 'none';
    if (cancelled) {
        applySettings({ theme: _obState.origTheme, button_opacity: _obState.origOpacity });
        if (!_obState.preview) persistSettings({ onboarding_completed: true });
    }
};

window.stepOnboardingWizard = async function(delta) {
    if (_obState.step === 1 && delta > 0) {
        const modEl = document.getElementById('ob-model-sel');
        const grdEl = document.getElementById('ob-grid-sel');
        if (modEl && grdEl) {
            const activeDev = (devicesState.devices || []).find(d => d.is_active) || (devicesState.devices || [])[0];
            const parts = String(grdEl.value || '5x3').split('x');
            const gc = Number(parts[0] || 5), gr = Number(parts[1] || 3);
            if (activeDev && activeDev.id) {
                try {
                    const r = await fetch(`/api/devices/${encodeURIComponent(activeDev.id)}/update`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ model: modEl.value, grid_cols: gc, grid_rows: gr })
                    });
                    if (r.ok) applyDevicesPayload(await r.json());
                } catch {}
            }
        }
    }
    if (_obState.step === 3 && delta > 0) {
        persistSettings({
            theme: _obState.theme,
            button_opacity: _obState.opacity,
            onboarding_completed: true
        });
        if (_obState.templateId && _obState.templateId !== 'none') {
            addExampleTemplate(_obState.templateId);
        }
        closeOnboardingWizard(false);
        switchNavPage('Editor');
        showToast('Setup complete! Click any key to customize.');
        return;
    }
    _obState.step = Math.max(1, Math.min(3, _obState.step + delta));
    _renderOnboardingStep();
};

function maybeAutoOpenOnboarding() {
    if (_obState.autoChecked) return;
    _obState.autoChecked = true;
    if (appSettings && appSettings.onboarding_completed) return;
    const profNames = Object.keys(allProfiles || {}).filter(n => !String(n).startsWith('__folder__'));
    if (profNames.length === 1) {
        const onlySlots = allProfiles[profNames[0]] || {};
        const anyConfigured = Object.values(onlySlots).some(s => s && s.action);
        if (!anyConfigured) {
            setTimeout(() => openOnboardingWizard(false), 600);
        }
    }
}

let _marketplaceItems = [];
let _marketplaceSource = '';

window.switchAddonsSubtab = function(tab) {
    const isMkt = tab === 'marketplace';
    const instBtn = document.getElementById('addons-tab-installed');
    const mktBtn = document.getElementById('addons-tab-marketplace');
    const instWrap = document.getElementById('addons-installed-wrap');
    const mktPanel = document.getElementById('addons-marketplace-panel');
    const mktBar = document.getElementById('marketplace-toolbar');
    if (instBtn) instBtn.className = isMkt ? 'btn-accent' : 'btn-primary';
    if (mktBtn) mktBtn.className = isMkt ? 'btn-primary' : 'btn-accent';
    if (instWrap) instWrap.style.display = isMkt ? 'none' : 'flex';
    if (mktPanel) mktPanel.style.display = isMkt ? 'block' : 'none';
    if (mktBar) mktBar.style.display = isMkt ? 'flex' : 'none';
    if (isMkt && _marketplaceItems.length === 0) {
        loadMarketplaceRegistry(false);
    }
};

window.loadMarketplaceRegistry = async function(force = false) {
    const hint = document.getElementById('marketplace-source-hint');
    if (hint) hint.textContent = 'Loading catalog...';
    try {
        const r = await fetch(`/api/marketplace/registry?force=${force ? 1 : 0}`);
        const d = await r.json();
        _marketplaceItems = Array.isArray(d.addons) ? d.addons : [];
        _marketplaceSource = d.source || 'local';
        if (hint) {
            hint.textContent = _marketplaceSource === 'github'
                ? 'Live catalog from GitHub Registry.'
                : 'Showing bundled offline catalog.';
        }
        renderMarketplaceGrid();
    } catch {
        if (hint) hint.textContent = 'Could not load marketplace catalog.';
    }
};

window.renderMarketplaceGrid = function() {
    const cont = document.getElementById('marketplace-list-container');
    const cntEl = document.getElementById('marketplace-count-label');
    if (!cont) return;
    const q = (document.getElementById('marketplace-search')?.value || '').trim().toLowerCase();
    const filtered = _marketplaceItems.filter(it => {
        if (!q) return true;
        const hay = `${it.name || ''} ${it.description || ''} ${it.author || ''} ${(it.tags || []).join(' ')}`.toLowerCase();
        return hay.includes(q);
    });
    if (cntEl) cntEl.textContent = `${filtered.length} available`;
    if (!filtered.length) {
        cont.innerHTML = `<div style="font-size:12px; color:var(--muted); padding:10px 0;">No matching add-ons found.</div>`;
        return;
    }
    cont.innerHTML = filtered.map(it => {
        const col = (it.color && it.color.startsWith('#')) ? it.color : 'var(--accent)';
        const tags = (Array.isArray(it.tags) ? it.tags : []).map(t =>
            `<span style="font-size:10px; font-weight:700; padding:2px 6px; border-radius:999px; background:var(--surface); color:var(--muted); border:1px solid var(--border);">${_escDevHtml(t)}</span>`
        ).join('');
        let btnHtml = `<button type="button" class="btn-primary" style="padding:6px 12px; font-size:12px;" onclick="installMarketplaceAddon('${_escDevHtml(it.id)}', this)">Install</button>`;
        if (it.update_available) {
            btnHtml = `<button type="button" class="btn-primary" style="padding:6px 12px; font-size:12px;" onclick="installMarketplaceAddon('${_escDevHtml(it.id)}', this)">Update to v${_escDevHtml(it.version)}</button>`;
        } else if (it.installed) {
            btnHtml = `<button type="button" class="btn-accent" style="padding:6px 12px; font-size:12px; color:#4ade80;" onclick="installMarketplaceAddon('${_escDevHtml(it.id)}', this)" title="Click to reinstall">Installed ✓</button>`;
        }
        return `<div style="display:flex; flex-direction:column; gap:10px; padding:14px; border-radius:10px; background:var(--bg); border:1px solid var(--border);">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                <div style="display:flex; align-items:center; gap:8px;">
                    <span style="width:10px; height:10px; border-radius:50%; background:${col}; flex-shrink:0;"></span>
                    <strong style="font-size:13.5px;">${_escDevHtml(it.name)}</strong>
                </div>
                <span style="font-size:11px; color:var(--muted); font-family:monospace;">v${_escDevHtml(it.version)}</span>
            </div>
            <div style="font-size:12px; color:var(--muted); line-height:1.45; flex:1;">${_escDevHtml(it.description || 'No description provided.')}</div>
            <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding-top:8px; border-top:1px solid var(--border);">
                <div style="display:flex; align-items:center; gap:5px; flex-wrap:wrap;">${tags}</div>
                ${btnHtml}
            </div>
        </div>`;
    }).join('');
};

window.installMarketplaceAddon = async function(addonId, btnEl) {
    const orig = btnEl ? btnEl.textContent : '';
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = 'Installing...'; }
    try {
        const r = await fetch('/api/marketplace/install', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: addonId })
        });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) {
            customAlert('Install Failed', d.message || 'Could not install add-on.');
        } else {
            showToast(d.message || 'Add-on installed!');
            await refreshAddons();
            await loadMarketplaceRegistry(false);
        }
    } catch {
        customAlert('Install Failed', 'Network error while installing add-on.');
    } finally {
        if (btnEl) { btnEl.disabled = false; btnEl.textContent = orig; }
    }
};

const _devState = { enabled: false, sim: { fw_update: false, app_update: false }, data_dir: '' };

function _ensureDevModal() {
    let m = document.getElementById('dev-sandbox-modal');
    if (m) return m;
    m = document.createElement('div');
    m.id = 'dev-sandbox-modal';
    m.className = 'modal-overlay';
    m.innerHTML = `
        <div class="modal-box" style="max-width:520px; width:92%;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                <h3 style="margin:0; font-size:16px; display:flex; align-items:center; gap:8px;">
                    <span>Dev Sandbox</span>
                    <span style="font-size:10px; font-weight:800; padding:2px 7px; border-radius:999px; background:rgba(168,85,247,0.18); color:#c084fc; border:1px solid rgba(168,85,247,0.45);">SOURCE ONLY</span>
                </h3>
                <button type="button" class="btn-accent" style="padding:4px 10px; font-size:15px; line-height:1;" aria-label="Close" onclick="closeDevSandboxModal()">&times;</button>
            </div>
            <p id="dev-sandbox-path" style="margin:0 0 14px 0; font-size:11.5px; color:var(--muted); font-family:monospace; word-break:break-all;"></p>

            <div style="font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--muted); margin-bottom:6px;">UI &amp; Install Flows</div>
            <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:8px; margin-bottom:14px;">
                <button type="button" class="btn-accent" onclick="runDevPreviewOnboarding()">Preview Onboarding Wizard</button>
                <button type="button" class="btn-accent" onclick="runDevAction('open_installer_ui')">Preview Installer UI</button>
                <button type="button" class="btn-accent" onclick="runDevAction('open_uninstaller_ui')">Preview Uninstaller UI</button>
                <button type="button" class="btn-accent" onclick="switchNavPage('Serial Console'); closeDevSandboxModal();">Open Serial Console</button>
            </div>

            <div style="font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--muted); margin-bottom:6px;">State Simulations (In-Memory)</div>
            <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:8px; margin-bottom:14px;">
                <button type="button" class="btn-accent" id="dev-sim-app-btn" onclick="runDevAction('toggle_sim_app_update')">Sim App Update: OFF</button>
                <button type="button" class="btn-accent" id="dev-sim-fw-btn" onclick="runDevAction('toggle_sim_fw_update')">Sim Firmware Update: OFF</button>
                <button type="button" class="btn-accent" onclick="showToast('Dev sandbox test toast notification')">Test Toast</button>
                <button type="button" class="btn-accent" onclick="customAlert('Dev Test Dialog', 'This is a simulated custom alert modal.')">Test Alert Modal</button>
            </div>

            <div style="font-size:11px; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:var(--muted); margin-bottom:6px;">Logs &amp; Data</div>
            <div style="display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:8px;">
                <button type="button" class="btn-accent" onclick="runDevAction('write_test_log')">Write Test Log Entries</button>
                <button type="button" class="btn-accent" onclick="runDevAction('open_appdata')">Open AppData Folder</button>
            </div>
        </div>
    `;
    m.addEventListener('click', (e) => { if (e.target === m) closeDevSandboxModal(); });
    document.body.appendChild(m);
    return m;
}

function _syncDevSimButtons() {
    const appBtn = document.getElementById('dev-sim-app-btn');
    const fwBtn = document.getElementById('dev-sim-fw-btn');
    if (appBtn) appBtn.textContent = `Sim App Update: ${_devState.sim.app_update ? 'ON' : 'OFF'}`;
    if (fwBtn) fwBtn.textContent = `Sim Firmware Update: ${_devState.sim.fw_update ? 'ON' : 'OFF'}`;
}

window.openDevSandboxModal = function() {
    if (!_devState.enabled) return;
    const m = _ensureDevModal();
    const p = document.getElementById('dev-sandbox-path');
    if (p) p.textContent = `Data dir: ${_devState.data_dir}`;
    _syncDevSimButtons();
    m.style.display = 'flex';
};

window.closeDevSandboxModal = function() {
    const m = document.getElementById('dev-sandbox-modal');
    if (m) m.style.display = 'none';
};

window.runDevPreviewOnboarding = function() {
    closeDevSandboxModal();
    if (typeof window.openOnboardingWizard === 'function') {
        window.openOnboardingWizard(true);
    } else {
        showToast('Onboarding wizard not built yet — ready to hook in!');
    }
};

window.runDevAction = async function(action) {
    if (!_devState.enabled) return;
    try {
        const r = await fetch('/api/dev/action', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action })
        });
        const d = await r.json().catch(() => ({}));
        if (d.sim) {
            _devState.sim = d.sim;
            _syncDevSimButtons();
        }
        if (action === 'toggle_sim_app_update') checkForAppUpdates(true);
        if (action === 'toggle_sim_fw_update') refreshDevicesList();
        if (d.message) showToast(d.message);
    } catch {
        showToast('Dev action failed');
    }
};

async function initDevSandbox() {
    try {
        const r = await fetch('/api/dev/info');
        if (!r.ok) return;
        const d = await r.json();
        if (!d || !d.dev_mode) return;
        _devState.enabled = true;
        _devState.data_dir = d.data_dir || '';
        if (d.sim) _devState.sim = d.sim;
        const pill = document.getElementById('header-dev-btn');
        if (pill) pill.style.display = 'inline-flex';
        window.addEventListener('keydown', (e) => {
            if (e.ctrlKey && e.shiftKey && (e.key === 'D' || e.key === 'd')) {
                e.preventDefault();
                const m = document.getElementById('dev-sandbox-modal');
                if (m && m.style.display === 'flex') closeDevSandboxModal();
                else openDevSandboxModal();
            }
        });
    } catch {}
}

