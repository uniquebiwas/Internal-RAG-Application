/**
 * Unified API Client with Fetch, Bearer Auth, and Refresh Token Rotation.
 */

const API_BASE = '/api';

class ApiClient {
  constructor() {
    this.accessToken = localStorage.getItem('access_token');
    this.refreshToken = localStorage.getItem('refresh_token');
  }

  setTokens(access, refresh) {
    this.accessToken = access;
    this.refreshToken = refresh;
    if (access) localStorage.setItem('access_token', access);
    else localStorage.removeItem('access_token');

    if (refresh) localStorage.setItem('refresh_token', refresh);
    else localStorage.removeItem('refresh_token');
  }

  clearTokens() {
    this.setTokens(null, null);
    localStorage.removeItem('current_user');
  }

  async request(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const headers = options.headers || {};

    if (this.accessToken) {
      headers['Authorization'] = `Bearer ${this.accessToken}`;
    }

    if (!(options.body instanceof FormData) && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }

    options.headers = headers;

    let response = await fetch(url, options);

    // If 401 Unauthorized, attempt refresh token rotation once
    if (response.status === 401 && this.refreshToken && !options._isRetry) {
      const refreshed = await this.rotateRefreshToken();
      if (refreshed) {
        options._isRetry = true;
        options.headers['Authorization'] = `Bearer ${this.accessToken}`;
        response = await fetch(url, options);
      } else {
        this.clearTokens();
        if (!window.location.pathname.includes('/login') && window.location.pathname !== '/') {
          window.location.href = '/login';
        }
      }
    }

    if (!response.ok) {
      let errDetail = 'Request failed';
      try {
        const data = await response.json();
        errDetail = data.detail || data.message || JSON.stringify(data);
      } catch (e) {
        errDetail = response.statusText || `${response.status}`;
      }
      const error = new Error(errDetail);
      error.status = response.status;
      throw error;
    }

    // Handle 204 No Content
    if (response.status === 204) return null;

    // Check if response is JSON
    const contentType = response.headers.get('content-type');
    if (contentType && contentType.includes('application/json')) {
      return await response.json();
    }
    return response;
  }

  async rotateRefreshToken() {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: this.refreshToken }),
      });
      if (res.ok) {
        const data = await res.json();
        this.setTokens(data.access_token, data.refresh_token);
        return true;
      }
    } catch (e) {
      console.error('Token refresh failed', e);
    }
    return false;
  }

  get(endpoint) {
    return this.request(endpoint, { method: 'GET' });
  }

  post(endpoint, data) {
    return this.request(endpoint, {
      method: 'POST',
      body: data instanceof FormData ? data : JSON.stringify(data),
    });
  }

  put(endpoint, data) {
    return this.request(endpoint, {
      method: 'PUT',
      body: JSON.stringify(data),
    });
  }

  patch(endpoint, data) {
    return this.request(endpoint, {
      method: 'PATCH',
      body: JSON.stringify(data),
    });
  }

  delete(endpoint) {
    return this.request(endpoint, { method: 'DELETE' });
  }
}

export const api = new ApiClient();

export function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

export function confirmDialog({
  title = 'Please Confirm',
  message = 'Are you sure you want to proceed?',
  confirmText = 'Confirm',
  cancelText = 'Cancel',
  danger = false
} = {}) {
  return new Promise((resolve) => {
    let modal = document.getElementById('app-confirm-modal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'app-confirm-modal';
      modal.className = 'modal-backdrop';
      modal.style.zIndex = '9999';
      document.body.appendChild(modal);
    }

    modal.innerHTML = `
      <div class="modal-card" style="max-width: 440px; box-shadow: 0 20px 25px -5px rgba(0,0,0,0.3); border-radius: 12px; padding: 22px;">
        <div class="modal-header" style="margin-bottom: 12px; border-bottom: 1px solid var(--border); padding-bottom: 10px; display: flex; align-items: center; justify-content: space-between;">
          <h3 class="modal-title" style="display: flex; align-items: center; gap: 8px; font-size: 16px; font-weight: 600; margin: 0;">
            ${danger ? '⚠️ ' : '❓ '}${escapeHtml(title)}
          </h3>
          <button class="modal-close" id="confirm-modal-close-btn" style="background: none; border: none; font-size: 20px; cursor: pointer; color: var(--text-muted);">&times;</button>
        </div>
        <div style="font-size: 14px; color: var(--text-main); margin-bottom: 22px; line-height: 1.5;">
          ${escapeHtml(message)}
        </div>
        <div style="display: flex; justify-content: flex-end; gap: 10px;">
          <button type="button" class="btn btn-secondary btn-sm" id="confirm-modal-cancel-btn">${escapeHtml(cancelText)}</button>
          <button type="button" class="btn ${danger ? 'btn-danger' : 'btn-primary'} btn-sm" id="confirm-modal-ok-btn">${escapeHtml(confirmText)}</button>
        </div>
      </div>
    `;

    function close(result) {
      modal.classList.remove('open');
      document.removeEventListener('keydown', handleKey);
      resolve(result);
    }

    function handleKey(e) {
      if (e.key === 'Escape') close(false);
      if (e.key === 'Enter') close(true);
    }

    modal.querySelector('#confirm-modal-close-btn').onclick = () => close(false);
    modal.querySelector('#confirm-modal-cancel-btn').onclick = () => close(false);
    modal.querySelector('#confirm-modal-ok-btn').onclick = () => close(true);
    document.addEventListener('keydown', handleKey);

    modal.classList.add('open');
    const defaultFocusBtn = modal.querySelector(danger ? '#confirm-modal-cancel-btn' : '#confirm-modal-ok-btn');
    if (defaultFocusBtn) defaultFocusBtn.focus();
  });
}

export function promptDialog({
  title = 'Enter Value',
  message = 'Please provide input:',
  placeholder = '',
  defaultValue = '',
  confirmText = 'Save',
  cancelText = 'Cancel',
} = {}) {
  return new Promise((resolve) => {
    let modal = document.getElementById('app-prompt-modal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'app-prompt-modal';
      modal.className = 'modal-backdrop';
      modal.style.zIndex = '9999';
      document.body.appendChild(modal);
    }

    modal.innerHTML = `
      <div class="modal-card" style="max-width: 440px; box-shadow: 0 20px 25px -5px rgba(0,0,0,0.3); border-radius: 12px; padding: 22px;">
        <div class="modal-header" style="margin-bottom: 12px; border-bottom: 1px solid var(--border); padding-bottom: 10px; display: flex; align-items: center; justify-content: space-between;">
          <h3 class="modal-title" style="font-size: 16px; font-weight: 600; margin: 0;">${escapeHtml(title)}</h3>
          <button class="modal-close" id="prompt-modal-close-btn" style="background: none; border: none; font-size: 20px; cursor: pointer; color: var(--text-muted);">&times;</button>
        </div>
        <div style="font-size: 13px; color: var(--text-muted); margin-bottom: 12px;">
          ${escapeHtml(message)}
        </div>
        <div class="form-group" style="margin-bottom: 20px;">
          <input type="text" id="prompt-modal-input" class="form-control" placeholder="${escapeHtml(placeholder)}" value="${escapeHtml(defaultValue)}">
        </div>
        <div style="display: flex; justify-content: flex-end; gap: 10px;">
          <button type="button" class="btn btn-secondary btn-sm" id="prompt-modal-cancel-btn">${escapeHtml(cancelText)}</button>
          <button type="button" class="btn btn-primary btn-sm" id="prompt-modal-ok-btn">${escapeHtml(confirmText)}</button>
        </div>
      </div>
    `;

    const input = modal.querySelector('#prompt-modal-input');

    function close(result) {
      modal.classList.remove('open');
      document.removeEventListener('keydown', handleKey);
      resolve(result);
    }

    function handleKey(e) {
      if (e.key === 'Escape') close(null);
      if (e.key === 'Enter') close(input.value.trim());
    }

    modal.querySelector('#prompt-modal-close-btn').onclick = () => close(null);
    modal.querySelector('#prompt-modal-cancel-btn').onclick = () => close(null);
    modal.querySelector('#prompt-modal-ok-btn').onclick = () => close(input.value.trim());
    document.addEventListener('keydown', handleKey);

    modal.classList.add('open');
    input.focus();
    input.select();
  });
}

export function showToast(message, type = 'info') {
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toast-container';
    container.className = 'toast-container';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.innerText = message;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(10px)';
    setTimeout(() => toast.remove(), 300);
  }, 4000);
}
