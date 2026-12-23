(function () {
  const vscode = acquireVsCodeApi();
  const byId = (id) => document.getElementById(id);
  const send = (command, extra = {}) => vscode.postMessage({ command, ...extra });
  let lastState;
  let chatPending = false;
  let pendingContent = '';
  let directoryProject;

  const showError = (text) => {
    byId('error').textContent = text || '';
    byId('error').hidden = !text;
  };
  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text;
    return node;
  };

  /** Renders the install steps; returns true while any mandatory step is still unapproved. */
  function renderRequirements(state) {
    const requirements = state.installation ? state.installation.requirements : [];
    const pending = requirements.filter((requirement) => !requirement.approved);
    byId('install-steps').hidden = !requirements.length;
    byId('install-pending').textContent = pending.length
      ? `Quedan ${pending.length} paso(s) por aprobar. El chat se habilitará cuando estén todos aprobados.`
      : 'Todos los pasos de instalación están aprobados.';
    byId('requirement-list').replaceChildren(
      ...requirements.map((requirement) => {
        const item = element('li', '', `${requirement.name}: ${requirement.action}`);
        if (requirement.command) item.append(' ', element('code', '', requirement.command));
        if (requirement.approved) {
          item.append(' ', element('em', '', '(aprobado)'));
        } else {
          const button = element('button', '', 'Aprobar');
          button.type = 'button';
          button.onclick = () => send('approveRequirement', { key: requirement.key });
          item.append(' ', button);
        }
        return item;
      })
    );
    return pending.length > 0;
  }

  function renderChat(state) {
    const usable = state.agents.filter(
      (agent) => agent.promptId || agent.hasResponseTemplate || agent.hasAgentInstructions
    );
    const select = byId('chat-agent');
    const previous = select.value;
    select.replaceChildren(
      ...usable.map((agent) => {
        const option = element('option', '', agent.name);
        option.value = agent.id;
        return option;
      })
    );
    if (usable.some((agent) => agent.id === previous)) select.value = previous;
    const hasAgent = usable.length > 0;
    const blocked = renderRequirements(state);
    byId('chat-empty').hidden = hasAgent;
    select.disabled = !hasAgent || chatPending || blocked;
    byId('chat-input').disabled = !hasAgent || chatPending || blocked;
    byId('chat-send').disabled = !hasAgent || chatPending || blocked;
    const log = byId('chat-log');
    log.replaceChildren(
      ...(state.chats[select.value] || []).map((message) => {
        const item = element('div', `chat-message ${message.role}`, '');
        item.append(
          element('strong', '', message.role === 'user' ? 'Tú' : 'Agente'),
          element('p', '', message.content)
        );
        return item;
      })
    );
    log.scrollTop = log.scrollHeight;
  }

  function render(state) {
    showError(state.projectsError);
    const installed = state.status === 'installed';
    byId('heading').textContent = installed ? 'AI Delivery · Chat' : 'AI Delivery · Proyectos';
    byId('status').hidden = installed;
    byId('status').textContent =
      state.status === 'none'
        ? 'Elige un proyecto para descargarlo.'
        : 'Indica la carpeta de respuestas antes de instalar el proyecto.';
    byId('choose').hidden = state.status !== 'none';
    byId('current').hidden = state.status !== 'downloaded';
    byId('chat-box').hidden = !installed;
    if (state.status === 'none') {
      directoryProject = undefined;
      const select = byId('project-select');
      const previous = select.value;
      select.replaceChildren(
        ...state.projects.map((project) => {
          const option = element('option', '', project.name);
          option.value = project.id;
          return option;
        })
      );
      if (state.projects.some((project) => project.id === previous)) select.value = previous;
      if (!state.projects.length)
        select.replaceChildren(element('option', '', 'No hay proyectos disponibles'));
      byId('download').disabled = !state.projects.length;
    } else if (state.status === 'downloaded') {
      byId('project-name').textContent = state.project.name;
      byId('project-description').textContent = state.project.description || '';
      byId('project-state').textContent = 'Estado: descargado, pendiente de instalar';
      byId('agent-list').replaceChildren(
        ...state.agents.map((agent) => element('li', '', agent.name + (agent.role ? ` (${agent.role})` : '')))
      );
      if (!state.agents.length) byId('agent-list').replaceChildren(element('li', '', 'El proyecto no tiene agentes asignados.'));
      if (directoryProject !== state.project.id) {
        directoryProject = state.project.id;
        byId('response-directory').value =
          state.project.response_output_dir || 'documentacion/respuestas';
      }
    } else {
      renderChat(state);
    }
  }

  byId('download').onclick = () => {
    const projectId = byId('project-select').value;
    if (projectId) send('download', { projectId });
  };
  byId('logout').onclick = () => send('logout');
  byId('install').onclick = () => {
    const directory = byId('response-directory').value;
    if (!directory.trim()) {
      showError('Indica la carpeta de respuestas Markdown antes de instalar.');
      return;
    }
    send('install', { directory });
  };
  byId('chat-agent').onchange = () => {
    if (lastState) renderChat(lastState);
  };
  byId('chat-send').onclick = () => {
    const agentId = byId('chat-agent').value;
    const content = byId('chat-input').value.trim();
    if (!agentId || !content || chatPending) return;
    chatPending = true;
    pendingContent = content;
    byId('chat-input').value = '';
    renderChat(lastState);
    send('chat', { agentId, content });
  };
  window.addEventListener('message', (event) => {
    const message = event.data;
    if (message.type === 'state') {
      lastState = message.state;
      chatPending = false;
      pendingContent = '';
      render(message.state);
    } else if (message.type === 'error') {
      chatPending = false;
      if (pendingContent && !byId('chat-input').value) byId('chat-input').value = pendingContent;
      pendingContent = '';
      showError(message.text);
      if (lastState && lastState.status === 'installed') renderChat(lastState);
    }
  });
  send('load');
})();
