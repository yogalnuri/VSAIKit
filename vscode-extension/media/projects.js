(function () {
  const vscode = acquireVsCodeApi();
  const byId = (id) => document.getElementById(id);
  const send = (command, extra = {}) => vscode.postMessage({ command, ...extra });
  const PROMPT_MAX_LENGTH = 20000;
  const STATUS_TEXT = {
    none: 'Elige un proyecto para descargarlo.',
    downloaded: 'Proyecto descargado. Pulsa Instalar para preparar el entorno local.',
    installed: 'Proyecto instalado. Elige los agentes que vas a usar.',
  };

  let agentsSignature = '';
  let chatPending = false;
  let pendingContent = '';
  const checkboxes = new Map();

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const show = (id, visible) => {
    byId(id).hidden = !visible;
  };
  const setError = (text) => {
    byId('error').textContent = text || '';
    byId('error').hidden = !text;
  };

  const renderChoose = (state) => {
    const select = byId('project-select');
    const previous = select.value;
    if (state.projects.length === 0) {
      const empty = el('option', '', 'No hay proyectos disponibles');
      empty.value = '';
      select.replaceChildren(empty);
    } else {
      select.replaceChildren(
        ...state.projects.map((project) => {
          const option = el('option', '', project.name);
          option.value = project.id;
          return option;
        })
      );
      if (state.projects.some((project) => project.id === previous)) select.value = previous;
    }
    byId('download').disabled = state.projects.length === 0;
  };

  const renderCurrent = (state) => {
    if (state.status === 'none') return;
    byId('project-name').textContent = state.project.name;
    byId('project-description').textContent = state.project.description || '';
    byId('project-state').textContent =
      state.status === 'installed'
        ? 'Estado: instalado'
        : 'Estado: descargado, pendiente de instalar';
    byId('install').hidden = state.status !== 'downloaded';
    byId('response-settings').hidden = state.status !== 'installed';
    if (state.status === 'installed' && document.activeElement !== byId('response-directory')) {
      byId('response-directory').value = state.responseDirectory;
    }
  };

  const buildAgentCard = (agent, prompt) => {
    const card = el('article', 'agent-card');
    const header = el('label', 'agent-header');
    const checkbox = el('input');
    checkbox.type = 'checkbox';
    checkbox.checked = agent.selected;
    checkbox.onchange = () => {
      const ids = [...checkboxes.values()]
        .filter((input) => input.checked)
        .map((input) => input.dataset.agentId);
      send('selectAgents', { ids });
    };
    checkbox.dataset.agentId = agent.id;
    checkboxes.set(agent.id, checkbox);
    header.append(
      checkbox,
      el('span', 'agent-name', agent.name),
      el('span', 'agent-role', agent.role)
    );
    card.append(header, el('p', 'notice', agent.description || ''));

    if (prompt) {
      const label = el('label', '', 'Prompt');
      const textarea = el('textarea');
      textarea.rows = 6;
      textarea.maxLength = PROMPT_MAX_LENGTH;
      textarea.value = prompt.text;
      label.append(textarea);
      const actions = el('div', 'actions');
      const save = el('button', '', 'Guardar prompt');
      save.type = 'button';
      save.onclick = () => send('savePrompt', { promptId: prompt.id, text: textarea.value });
      actions.append(save);
      if (prompt.overridden) {
        const reset = el('button', 'secondary', 'Restaurar original');
        reset.type = 'button';
        reset.onclick = () => send('resetPrompt', { promptId: prompt.id });
        actions.append(reset);
      }
      card.append(label, actions);
    }
    return card;
  };

  const renderAgents = (state) => {
    const signature = JSON.stringify([
      state.agents.map(({ selected, ...rest }) => rest),
      state.prompts,
    ]);
    if (signature !== agentsSignature) {
      agentsSignature = signature;
      checkboxes.clear();
      const promptsById = new Map(state.prompts.map((prompt) => [prompt.id, prompt]));
      byId('agent-list').replaceChildren(
        ...state.agents.map((agent) =>
          buildAgentCard(agent, agent.promptId ? promptsById.get(agent.promptId) : undefined)
        )
      );
    }
    for (const agent of state.agents) {
      const checkbox = checkboxes.get(agent.id);
      if (checkbox) checkbox.checked = agent.selected;
    }
  };

  const renderChat = (state) => {
    const usable = state.agents.filter((agent) => agent.selected && (agent.promptId || agent.hasResponseTemplate));
    const select = byId('chat-agent');
    const previous = select.value;
    select.replaceChildren(
      ...usable.map((agent) => {
        const option = el('option', '', agent.name);
        option.value = agent.id;
        return option;
      })
    );
    if (usable.some((agent) => agent.id === previous)) select.value = previous;
    const hasAgent = usable.length > 0;
    byId('chat-empty').hidden = hasAgent;
    byId('chat-input').disabled = !hasAgent || chatPending;
    byId('chat-send').disabled = !hasAgent || chatPending;

    const log = byId('chat-log');
    const messages = state.chats[select.value] || [];
    log.replaceChildren(
      ...messages.map((message) => {
        const item = el('div', `chat-message ${message.role}`);
        item.append(
          el('strong', '', message.role === 'user' ? 'Tú' : 'Agente'),
          el('p', '', message.content)
        );
        return item;
      })
    );
    log.scrollTop = log.scrollHeight;
  };

  const render = (state) => {
    setError(state.projectsError);
    byId('status').textContent = STATUS_TEXT[state.status];
    show('choose', state.status === 'none');
    show('current', state.status !== 'none');
    show('agents', state.status === 'installed');
    show('chat-box', state.status === 'installed');
    renderChoose(state);
    renderCurrent(state);
    if (state.status === 'installed') {
      renderAgents(state);
      renderChat(state);
    }
  };

  byId('download').onclick = () => {
    const projectId = byId('project-select').value;
    if (projectId) send('download', { projectId });
  };
  byId('install').onclick = () => send('install');
  byId('leave').onclick = () => send('leave');
  byId('save-response-directory').onclick = () =>
    send('saveResponseDirectory', { directory: byId('response-directory').value });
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
    byId('chat-send').disabled = true;
    byId('chat-input').disabled = true;
    send('chat', { agentId, content });
  };

  let lastState;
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
      setError(message.text);
      if (lastState) renderChat(lastState);
    }
  });

  send('load');
})();
