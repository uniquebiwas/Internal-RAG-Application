/**
 * Authentication and Session Management Service.
 */

import { api, confirmDialog, showToast } from './api.js';
import './layout.js';

export async function login(email, password) {
  try {
    const data = await api.post('/auth/login', { email, password });
    api.setTokens(data.access_token, data.refresh_token);
    localStorage.setItem('current_user', JSON.stringify(data.user));
    return data.user;
  } catch (err) {
    showToast(
      err.status === 401 ? 'Email or password is incorrect. Please try again.' : err.message,
      'error'
    );
    throw err;
  }
}

export async function logout() {
  const confirmed = await confirmDialog({
    title: 'Sign out',
    message: 'Are you sure you want to sign out?',
    confirmText: 'Sign out',
  });
  if (!confirmed) return;

  try {
    await api.post('/auth/logout', {});
  } catch (error) {
    console.warn('Logout audit request failed; clearing the local session.', error);
  } finally {
    api.clearTokens();
    window.location.href = '/';
  }
}

export function getCurrentUser() {
  const userJson = localStorage.getItem('current_user');
  if (!userJson) return null;
  try {
    return JSON.parse(userJson);
  } catch {
    return null;
  }
}

export async function checkAuth(requiredRole = null) {
  const token = localStorage.getItem('access_token');
  if (!token) {
    if (window.location.pathname !== '/' && !window.location.pathname.includes('/login')) {
      window.location.href = '/';
    }
    return null;
  }

  try {
    const user = await api.get('/auth/me');
    localStorage.setItem('current_user', JSON.stringify(user));
    const roleName = user.role ? user.role.name : 'user';
    const currentPath = window.location.pathname;

    if (roleName === 'super_admin' && currentPath !== '/admin/platform.html') {
      window.location.href = '/admin/platform.html';
      return null;
    }

    const authorizedRoles = requiredRole === 'admin'
      ? ['admin', 'org_admin']
      : (requiredRole ? [requiredRole] : null);
    if (authorizedRoles && !authorizedRoles.includes(roleName)) {
      showToast('Access denied: Unauthorized role.', 'error');
      window.location.href = '/';
      return null;
    }

    if (user.organization_id) {
      try {
        const organization = await api.get('/organizations/me');
        const titleEl = document.querySelector('.sidebar-title');
        const subtitleEl = document.querySelector('.sidebar-subtitle');
        const logoEl = document.querySelector('.logo-badge');
        if (titleEl) titleEl.textContent = organization.name;
        if (subtitleEl) subtitleEl.textContent = 'Organization Portal';
        if (logoEl) {
          const initials = organization.name
            .split(/\s+/)
            .filter(Boolean)
            .map(part => part[0])
            .join('')
            .toUpperCase()
            .slice(0, 2);
          logoEl.textContent = initials || 'AI';
          if (organization.logo_url) {
            try {
              const logoUrl = new URL(organization.logo_url, window.location.origin);
              if (['http:', 'https:'].includes(logoUrl.protocol)) {
                const image = document.createElement('img');
                image.src = logoUrl.href;
                image.alt = `${organization.name} logo`;
                image.style.width = '100%';
                image.style.height = '100%';
                image.style.objectFit = 'cover';
                logoEl.textContent = '';
                logoEl.appendChild(image);
              }
            } catch (e) {
              console.warn('Organization logo URL is invalid.');
            }
          }
        }
        if (currentPath === '/admin/index.html' || currentPath === '/admin' || currentPath === '/admin/') {
          const heading = document.querySelector('.topbar-title');
          if (heading) heading.textContent = `${organization.name} Overview`;
        }
      } catch (err) {
        showToast(`Could not load organization branding: ${err.message}`, 'error');
      }
    }

    // Populate user profile elements if present
    const nameEl = document.getElementById('user-profile-name');
    const roleEl = document.getElementById('user-profile-role');
    const avatarEl = document.getElementById('user-profile-avatar');

    if (nameEl) nameEl.innerText = user.full_name;
    if (roleEl) roleEl.innerText = user.role ? user.role.name.toUpperCase() : 'USER';
    if (avatarEl) {
      const initials = user.full_name
        .split(' ')
        .map(n => n[0])
        .join('')
        .toUpperCase()
        .slice(0, 2);
      avatarEl.innerText = initials;
    }

    return user;
  } catch (err) {
    api.clearTokens();
    if (window.location.pathname !== '/' && !window.location.pathname.includes('/login')) {
      window.location.href = '/';
    }
    return null;
  }
}
