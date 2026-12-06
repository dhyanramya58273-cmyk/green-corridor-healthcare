/**
 * Driver Login Screen — Supabase Auth via FastAPI
 * Never hardcodes credentials or uses mock authentication.
 */

import { BackendApi } from '../../shared/services/api.interface.js';

export function renderLoginScreen(container, handlers) {
  container.innerHTML = `
    <div class="drv-login-wrap">
      <div class="drv-card" style="padding:22px 18px;">
        <img src="/shared/assets/green_corridor_logo.jpg" alt="Green Corridor Logo" class="drv-login-logo">
        <h1 style="font-size:20px;font-weight:800;text-align:center;margin-bottom:4px;">Ambulance Driver Sign In</h1>
        <p style="font-size:12.5px;color:var(--drv-text-sec);text-align:center;margin-bottom:18px;">
          Bengaluru Healthcare Corridor &bull; Shadow Stack
        </p>

        <form id="driverLoginForm">
          <div class="drv-field">
            <label class="drv-label" for="inpDriverId">Driver ID</label>
            <input type="text" id="inpDriverId" class="drv-input" placeholder="Enter Driver ID" autocomplete="username" required>
          </div>

          <div class="drv-field">
            <label class="drv-label" for="inpDriverPass">Password</label>
            <div class="drv-pw-wrap">
              <input type="password" id="inpDriverPass" class="drv-input" style="padding-right:64px;" placeholder="Enter Password" autocomplete="current-password" required>
              <button type="button" id="btnTogglePw" class="drv-pw-btn" aria-label="Show or hide password">Show</button>
            </div>
          </div>

          <div id="loginErrBox" style="display:none;color:var(--drv-critical);font-size:12.5px;font-weight:600;margin-bottom:10px;"></div>

          <button type="submit" id="btnDriverSignIn" class="drv-btn drv-btn-primary">Sign In</button>
        </form>
      </div>
    </div>
  `;

  const pwInput = document.getElementById('inpDriverPass');
  const toggleBtn = document.getElementById('btnTogglePw');
  toggleBtn?.addEventListener('click', () => {
    const isHidden = pwInput.type === 'password';
    pwInput.type = isHidden ? 'text' : 'password';
    toggleBtn.textContent = isHidden ? 'Hide' : 'Show';
  });

  document.getElementById('driverLoginForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const driverId = document.getElementById('inpDriverId').value.trim();
    const password = pwInput.value;
    const errBox = document.getElementById('loginErrBox');
    const submitBtn = document.getElementById('btnDriverSignIn');

    if (!driverId || !password) {
      errBox.style.display = 'block';
      errBox.textContent = 'Enter both Driver ID and Password.';
      return;
    }

    errBox.style.display = 'none';
    submitBtn.disabled = true;
    submitBtn.textContent = 'Signing in...';

    try {
      const session = await BackendApi.login(driverId, password, 'driver');
      if (session?.user?.role !== 'DRIVER') {
        await BackendApi.logout('driver');
        errBox.style.display = 'block';
        errBox.textContent = 'This account is not authorized for the Driver Application.';
        return;
      }
      if (!session?.user?.assigned_ambulance_id) {
        await BackendApi.logout('driver');
        errBox.style.display = 'block';
        errBox.textContent = 'Ambulance not assigned. Contact an administrator.';
        return;
      }
      pwInput.value = '';
      handlers.onLoginSuccess(session);
    } catch (err) {
      errBox.style.display = 'block';
      errBox.textContent = err?.message || 'Sign in failed. Check your Driver ID and password.';
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Sign In';
    }
  });
}
