(function () {
  const vscode = acquireVsCodeApi();
  const byId = (id) => document.getElementById(id);
  const send = (command, extra = {}) => vscode.postMessage({ command, ...extra });
  const GOOGLE_G =
    '<svg aria-hidden="true" viewBox="0 0 48 48" width="18" height="18"><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.1C12.4 13.6 17.7 9.5 24 9.5z"/><path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.6 5.9c4.4-4.1 7-10.1 7-17.6z"/><path fill="#FBBC05" d="M10.5 28.7c-.5-1.5-.8-3-.8-4.7s.3-3.2.8-4.7l-7.9-6.1C.9 16.5 0 20.1 0 24s.9 7.5 2.6 10.8l7.9-6.1z"/><path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.8 2.3-8.3 2.3-6.3 0-11.6-4.2-13.5-9.9l-7.9 6.1C6.5 42.6 14.6 48 24 48z"/></svg>';
  const AUTH_FIELDS = ['field-password', 'field-code', 'field-new', 'field-confirm'];
  const AUTH_STEPS = {
    identify: { title: 'Iniciar sesión', submit: 'Continuar', fields: [] },
    password: { title: 'Iniciar sesión', submit: 'Entrar', fields: ['field-password'] },
    activation: {
      title: 'Establecer contraseña',
      description: 'Introduce el código facilitado por el administrador.',
      submit: 'Guardar contraseña',
      fields: ['field-code', 'field-new', 'field-confirm'],
    },
    initial_administrator: {
      title: 'Establecer contraseña',
      submit: 'Guardar contraseña',
      fields: ['field-new', 'field-confirm'],
    },
    password_change: {
      title: 'Actualizar contraseña',
      description: 'Tu contraseña ha caducado.',
      submit: 'Guardar contraseña',
      fields: ['field-new', 'field-confirm'],
    },
  };
  let lastAuthStep;

  byId('auth-form').onsubmit = (event) => {
    event.preventDefault();
    byId('auth-submit').disabled = true;
    send('authSubmit', {
      email: byId('auth-email').value,
      password: byId('auth-password').value,
      code: byId('auth-code').value,
      newPassword: byId('auth-new').value,
      confirm: byId('auth-confirm').value,
    });
  };
  byId('auth-reset').onclick = () => send('authReset');

  const renderSso = (providers, disabled) => {
    byId('sso-providers').replaceChildren(
      ...providers.map((provider) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'sso-button';
        button.disabled = disabled;
        if (provider.id === 'google') {
          const icon = document.createElement('span');
          icon.className = 'sso-icon';
          icon.innerHTML = GOOGLE_G;
          button.append(icon);
        }
        const label = document.createElement('span');
        label.textContent = `Continuar con ${provider.name}`;
        button.append(label);
        button.onclick = () => {
          button.disabled = true;
          send('ssoStart', { id: provider.id });
        };
        return button;
      })
    );
  };

  const renderAuth = (data) => {
    byId('session').hidden = !data.loggedIn;
    byId('auth').hidden = data.loggedIn;
    if (data.loggedIn) {
      byId('sso-box').hidden = true;
      return;
    }
    const copy = AUTH_STEPS[data.step] ?? AUTH_STEPS.identify;
    if (lastAuthStep !== data.step) {
      for (const id of ['auth-password', 'auth-code', 'auth-new', 'auth-confirm'])
        byId(id).value = '';
      lastAuthStep = data.step;
    }
    if (data.email) byId('auth-email').value = data.email;
    byId('field-email').hidden = data.step !== 'identify';
    for (const id of AUTH_FIELDS) byId(id).hidden = !copy.fields.includes(id);
    byId('auth-title').textContent = copy.title;
    const description =
      copy.description ??
      (data.step === 'identify' ? 'Introduce tu correo para continuar.' : `Usuario: ${data.email}`);
    byId('auth-description').textContent = description;
    byId('auth-submit').textContent = copy.submit;
    byId('auth-submit').disabled = Boolean(data.ssoPending);
    byId('auth-reset').hidden = data.step === 'identify';
    byId('auth-notice').textContent = data.notice || '';
    byId('auth-notice').hidden = !data.notice;
    byId('auth-error').textContent = data.error || '';
    byId('auth-error').hidden = !data.error;
    renderSso(data.providers ?? [], Boolean(data.ssoPending));
    byId('sso-box').hidden = !(data.providers ?? []).length;
  };

  byId('open-projects').onclick = () => send('openProjects');
  byId('logout').onclick = () => send('logout');
  byId('settings').onclick = () => send('settings');

  window.addEventListener('message', ({ data }) => {
    if (data.type === 'auth') renderAuth(data);
    if (data.type === 'status') byId('status').textContent = data.text;
  });
  send('ready');
})();
