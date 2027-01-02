(function () {
  const vscode = acquireVsCodeApi();
  const byId = (id) => document.getElementById(id);
  const send = (command, extra = {}) => vscode.postMessage({ command, ...extra });
  let lastState;
  let chatPending = false;
  let pendingContent = '';
  let directoryProject;
  let versionInfo;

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
  const spinner = () => {
    const node = element('span', 'spinner', '');
    node.setAttribute('aria-hidden', 'true');
    return node;
  };

  function renderVersion() {
    byId('version-info').hidden = !versionInfo;
    if (versionInfo) {
      const installed = versionInfo.installed || 'desconocida';
      const published = versionInfo.published || 'desconocida';
      byId('version-info').textContent = versionInfo.pending
        ? 'Comprobando la versión publicada…'
        : versionInfo.error
          ? `No se pudo comprobar la versión publicada: ${versionInfo.error}`
          : versionInfo.updateAvailable
            ? `Hay una versión publicada nueva. Instalada: ${installed} · Publicada: ${published}.`
            : `El proyecto está en la versión publicada (${published}).`;
    }
    byId('update-project').hidden = !(versionInfo && versionInfo.updateAvailable);
  }

  /** Renders the install steps; returns true while any mandatory step is still unapproved. */
  function renderRequirements(state) {
    const requirements = state.installation ? state.installation.requirements : [];
    const pending = requirements.filter((requirement) => !requirement.approved);
    byId('install-box').hidden = !requirements.length || (state.status === 'installed' && !pending.length);
    byId('install-pending').textContent = pending.length
      ? `Quedan ${pending.length} paso(s) por aprobar. Aprúebalos antes de instalar.`
      : 'Todos los pasos de instalación están aprobados.';
    byId('install').disabled = pending.length > 0;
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

  const chatModelsByProject = {};
  const chatModelsRequested = new Set();

  /** Model lists depend on the project, on which of its providers are connected, and on the selected provider. */
  function modelCacheKey(state, providerKind) {
    const connected = (state.providers || []).filter((provider) => provider.connected).map((provider) => provider.kind);
    return `${state.project ? state.project.id : ''}|${connected.join(',')}|${providerKind}`;
  }

  function renderChat(state) {
    const usable = (state.agents || []).filter(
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
    const installed = state.status === 'installed';
    const connectedCount = (state.providers || []).filter((provider) => provider.connected).length;
    const providers = state.providers || [];
    const providerSelect = byId('chat-provider');
    const previousProvider = providerSelect.value;
    providerSelect.replaceChildren(
      ...providers.map((provider) => {
        const option = element('option', '', provider.connected ? provider.name : `${provider.name} (sin conectar)`);
        option.value = provider.kind;
        return option;
      })
    );
    const chosenProvider = providers.some((provider) => provider.kind === previousProvider)
      ? previousProvider
      : (providers.find((provider) => provider.connected) || providers[0] || {}).kind;
    if (chosenProvider) providerSelect.value = chosenProvider;
    const selectedProviderState = providers.find((provider) => provider.kind === chosenProvider);
    const providerConnected = Boolean(selectedProviderState && selectedProviderState.connected);
    const connectButton = byId('connect-provider');
    connectButton.hidden = !(selectedProviderState && !providerConnected && selectedProviderState.key);
    connectButton.onclick = () => send('approveRequirement', { key: selectedProviderState.key });
    // Models are requested for the selected provider only, once per cache key.
    const cacheKey = chosenProvider ? modelCacheKey(state, chosenProvider) : '';
    if (installed && state.project && providerConnected && !chatModelsRequested.has(cacheKey)) {
      chatModelsRequested.add(cacheKey);
      send('chatModels', { providerKind: chosenProvider, requestKey: cacheKey });
    }
    const modelCache = cacheKey ? chatModelsByProject[cacheKey] : undefined;
    const models = modelCache ? modelCache.options : [];
    const modelSelect = byId('chat-model');
    const previousModel = modelSelect.value;
    modelSelect.replaceChildren(
      ...models.map((item) => {
        const label = item.retired ? `${item.modelId} (retirado)` : item.modelId;
        const option = element('option', item.retired ? 'model-retired' : '', item.available ? label : `${item.modelId} (no disponible)`);
        option.value = JSON.stringify([item.providerKind, item.modelId]);
        option.disabled = !item.available;
        return option;
      })
    );
    const modelStillAvailable = models.some(
      (item) => JSON.stringify([item.providerKind, item.modelId]) === previousModel
    );
    if (modelStillAvailable) modelSelect.value = previousModel;
    else if (previousModel) modelSelect.selectedIndex = -1;
    const modelRemoved =
      Boolean(previousModel) && modelCache && previousProvider === chosenProvider && !modelStillAvailable;
    const hasAgent = installed && usable.length > 0;
    // Pending steps only block chatting before installation; a newly added provider must not lock the others.
    const blocked = renderRequirements(state) && !installed;
    const hasModel = models.length > 0 && Boolean(modelSelect.value);
    const selectedModel = models.find(
      (item) => JSON.stringify([item.providerKind, item.modelId]) === modelSelect.value
    );
    byId('chat-temperature-notice').hidden = !(selectedModel && !selectedModel.temperatureSupported);
    byId('chat-retired-notice').hidden = !(selectedModel && selectedModel.retired);
    byId('chat-retired-notice').textContent = selectedModel && selectedModel.retired
      ? `Este modelo está retirado por el proveedor.${selectedModel.retired.replacement ? ` Se recomienda ${selectedModel.retired.replacement}.` : ''}`
      : '';
    let emptyText = '';
    if (!installed) emptyText = 'Instala el proyecto para chatear con sus agentes.';
    else if (!usable.length) emptyText = 'No hay agentes con instrucciones disponibles para chatear.';
    else if (!connectedCount) emptyText = 'Conecta un proveedor de IA del proyecto para cargar sus modelos.';
    else if (!providerConnected && selectedProviderState && !selectedProviderState.key)
      emptyText = 'El proveedor seleccionado no tiene requisito en el proyecto local. Actualiza el proyecto para configurarlo.';
    else if (!providerConnected)
      emptyText = 'Conecta el proveedor seleccionado en la sección de proveedores para usar sus modelos.';
    else if (modelCache && modelCache.error) emptyText = modelCache.error;
    else if (!modelCache) emptyText = '';
    else if (modelRemoved)
      emptyText = 'El modelo elegido ya no está asignado al proyecto. Selecciona otro modelo.';
    else if (!models.length)
      emptyText = 'El proveedor no devolvió modelos. Revisa su configuración o inicia sesión en GitHub Copilot.';
    byId('models-loading').hidden = !(installed && providerConnected && !modelCache);
    byId('chat-empty').hidden = !emptyText;
    byId('chat-empty').textContent = emptyText;
    providerSelect.disabled = !installed || chatPending || blocked || !providers.length;
    modelSelect.disabled = !installed || chatPending || blocked || models.length === 0;
    select.disabled = !hasAgent || chatPending || blocked;
    byId('chat-input').disabled = !hasAgent || chatPending || blocked || !hasModel;
    byId('chat-send').disabled = !hasAgent || chatPending || blocked || !hasModel;
    const log = byId('chat-log');
    const history = [...(state.chats[select.value] || [])];
    if (chatPending) {
      history.push({ role: 'user', content: pendingContent });
      history.push({ role: 'assistant', content: 'Consultando al modelo…', pending: true });
    }
    log.replaceChildren(
      ...history.map((message) => {
        const item = element('div', `chat-message ${message.role}`, '');
        const label = element('strong', '', message.role === 'user' ? 'Tú' : 'Agente');
        if (message.pending) label.prepend(spinner(), ' ');
        item.append(label, element('p', '', message.content));
        return item;
      })
    );
    log.scrollTop = log.scrollHeight;
  }

  let ragBusy = false;

  function renderRag(state) {
    const rag = state.rag;
    const enabled = Boolean(rag) && state.status === 'installed';
    byId('rag-card').classList.toggle('disabled', !enabled);
    byId('rag-card').setAttribute('aria-disabled', String(!enabled));
    byId('rag-name').textContent = rag ? `RAG: ${rag.name}` : 'Este proyecto no tiene RAG configurado.';
    byId('rag-sources').textContent = rag ? `Fuentes cargadas: ${rag.sources}` : '';
    byId('rag-upload').disabled = !enabled || ragBusy;
  }

  function render(state) {
    showError(state.projectsError);
    const installed = state.status === 'installed';
    if (installed) send('checkVersion');
    byId('heading').textContent = installed ? 'Argos · Chat' : 'Argos · Proyectos';
    byId('status').hidden = installed;
    byId('chat-box').hidden = !installed;
    byId('status').textContent =
      state.status === 'none'
        ? 'Elige un proyecto para descargarlo.'
        : 'Indica la carpeta de respuestas antes de instalar el proyecto.';
    byId('choose').hidden = state.status !== 'none';
    byId('current').hidden = state.status !== 'downloaded';
    byId('installed').hidden = !installed;
    if (!installed) versionInfo = undefined;
    renderVersion();
    renderRag(state);
    if (installed) {
      byId('installed-name').textContent = state.project.name;
    }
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
    }
    renderChat(state);
  }

  byId('download').onclick = () => {
    const projectId = byId('project-select').value;
    if (projectId) send('download', { projectId });
  };
  byId('logout').onclick = () => send('logout');
  byId('check-version').onclick = () => {
    versionInfo = { pending: true };
    byId('version-info').textContent = 'Comprobando la versión publicada…';
    byId('version-info').hidden = false;
    byId('update-project').hidden = true;
    send('checkVersion');
  };
  byId('update-project').onclick = () => {
    versionInfo = undefined;
    send('updateProject');
  };
  byId('install').onclick = () => {
    const directory = byId('response-directory').value;
    if (!directory.trim()) {
      showError('Indica la carpeta de respuestas Markdown antes de instalar.');
      return;
    }
    send('install', { directory });
  };
  byId('chat-provider').onchange = () => {
    if (lastState) renderChat(lastState);
  };
  byId('chat-agent').onchange = () => {
    if (lastState) renderChat(lastState);
  };
  byId('chat-send').onclick = () => {
    showError('');
    const agentId = byId('chat-agent').value;
    const model = byId('chat-model').value;
    const content = byId('chat-input').value.trim();
    if (!agentId || !model || !content || chatPending) return;
    chatPending = true;
    pendingContent = content;
    byId('chat-input').value = '';
    renderChat(lastState);
    send('chat', { agentId, content, model });
  };

  byId('rag-upload').onclick = () => {
    if (ragBusy) return;
    ragBusy = true;
    byId('rag-notice').hidden = true;
    byId('rag-loading').hidden = false;
    if (lastState) renderRag(lastState);
    send('uploadRag');
  };
  window.addEventListener('message', (event) => {
    const message = event.data;
    if (message.type === 'state') {
      lastState = message.state;
      chatPending = false;
      pendingContent = '';
      ragBusy = false;
      byId('rag-loading').hidden = true;
      render(message.state);
    } else if (message.type === 'versionCheck') {
      versionInfo = message.check;
      renderVersion();
    } else if (message.type === 'chatModels') {
      chatModelsByProject[message.requestKey] = { options: message.options, error: message.error || '' };
      if (lastState) renderChat(lastState);
    } else if (message.type === 'reloadModels') {
      chatModelsRequested.clear();
      Object.keys(chatModelsByProject).forEach((key) => delete chatModelsByProject[key]);
      if (lastState && lastState.status === 'installed') renderChat(lastState);
    } else if (message.type === 'ragNotice') {
      ragBusy = false;
      byId('rag-loading').hidden = true;
      byId('rag-notice').textContent = message.text;
      byId('rag-notice').hidden = false;
      if (lastState) renderRag(lastState);
    } else if (message.type === 'error') {
      chatPending = false;
      ragBusy = false;
      byId('rag-loading').hidden = true;
      if (pendingContent && !byId('chat-input').value) byId('chat-input').value = pendingContent;
      pendingContent = '';
      showError(message.text);
      if (lastState) renderRag(lastState);
      if (lastState && lastState.status === 'installed') renderChat(lastState);
    }
  });
  send('load');
})();
