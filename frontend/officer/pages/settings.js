/**
 * Settings Page — Traffic Officer Dashboard
 */

import { icon } from '../../shared/icons/lucide.js';
import { escapeHtml } from '../../shared/utils/dom.js';

export function renderSettingsPage(container, state, onLogout) {
  const user = state?.user;
  container.innerHTML = `
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:14px;">
      <div class="off-card">
        <div class="off-card-title" style="margin-bottom:12px;">Officer Profile</div>
        <div class="off-kv-list">
          <span class="off-kv-label">Officer Name</span><span class="off-kv-val">${escapeHtml(user?.full_name || 'Officer')}</span>
          <span class="off-kv-label">Staff ID</span><span class="off-kv-val">${escapeHtml(user?.staff_id || '—')}</span>
          <span class="off-kv-label">Organization</span><span class="off-kv-val">${escapeHtml(user?.organization_id || 'BLR-HEALTH-01')}</span>
          <span class="off-kv-label">Team</span><span class="off-kv-val">Shadow Stack</span>
        </div>
      </div>

      <div class="off-card">
        <div class="off-card-title" style="margin-bottom:12px;">Connection Status</div>
        <div class="off-kv-list">
          <span class="off-kv-label">Authentication</span><span class="off-kv-val" style="color:var(--off-green-dark);">Supabase Auth Active</span>
          <span class="off-kv-label">GPS Stream</span><span class="off-kv-val" style="color:var(--off-green-dark);">Smartphone GPS (Phase 2)</span>
          <span class="off-kv-label">Camera Service</span><span class="off-kv-val" style="color:var(--off-text-sec);">Camera unavailable</span>
          <span class="off-kv-label">Municipal Signals</span><span class="off-kv-val" style="color:var(--off-text-sec);">Not connected</span>
        </div>
      </div>

      <div class="off-card">
        <div class="off-card-title" style="margin-bottom:12px;">Notification Preferences</div>
        <label style="display:flex;align-items:center;justify-content:space-between;padding:8px 0;font-size:13px;">
          <span>Priority P1 Critical alerts</span>
          <input type="checkbox" checked>
        </label>
        <label style="display:flex;align-items:center;justify-content:space-between;padding:8px 0;font-size:13px;">
          <span>GPS unavailable warnings</span>
          <input type="checkbox" checked>
        </label>
      </div>

      <div class="off-card">
        <div class="off-card-title" style="margin-bottom:12px;">Account Settings</div>
        <p style="font-size:12.5px;color:var(--off-text-sec);margin-bottom:12px;">
          Sign out to clear your active officer session token from this browser.
        </p>
        <button type="button" class="off-btn" id="btnOfficerLogout">
          ${icon('logOut', 15)} <span>Sign Out</span>
        </button>
      </div>
    </div>
  `;

  document.getElementById('btnOfficerLogout')?.addEventListener('click', () => {
    onLogout?.();
  });
}
