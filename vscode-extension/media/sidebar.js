(function () {
  const vscode = acquireVsCodeApi();
  const byId = (id) => document.getElementById(id);
  const send = (command, extra = {}) => vscode.postMessage({ command, ...extra });
  let agents = [];
  let models = [];
  let busy = false;
  const updateBusy = () => {
    for (const id of ['run', 'approve', 'reject', 'assign']) byId(id).disabled = busy;
  };
  const option = (value, label) => {
    const element = document.createElement('option');
    element.value = value;
    element.textContent = label;
    return element;
  };
  function showModel() {
    const agent = agents.find((item) => item.id === byId('agent').value);
    if (agent) byId('model').value = agent.llm_model_id;
  }
  byId('agent').addEventListener('change', showModel);
  byId('refresh').onclick = () => send('refresh');
  byId('login').onclick = () => send('login');
  byId('sso').onclick = () => send('sso');
  byId('logout').onclick = () => send('logout');
  byId('settings').onclick = () => send('settings');
  byId('assign').onclick = () => send('assign', { agent: byId('agent').value, model: byId('model').value });
  byId('offline').onchange = () => send('offline', { value: byId('offline').checked });
  byId('run').onclick = () => send('run', { ticket: byId('ticket').value });
  byId('approve').onclick = () => send('approve', { approved: true, feedback: byId('feedback').value });
  byId('reject').onclick = () => send('approve', { approved: false, feedback: byId('feedback').value });
  byId('design').onclick = () => send('design');
  byId('accept').onclick = () => send('accept');

  window.addEventListener('message', ({ data }) => {
    if (data.type === 'status') byId('status').textContent = data.text;
    if (data.type === 'busy') { busy = data.value; updateBusy(); }
    if (data.type === 'offline') byId('offline').checked = data.value;
    if (data.type === 'ticket') byId('ticket').value = data.value;
    if (data.type === 'context') {
      byId('context').textContent = data.text;
    }
    if (data.type === 'profiles') {
      agents = data.agents; models = data.models;
      byId('agent').replaceChildren(...agents.map((a) => option(a.id, `${a.name} (${a.role})`)));
      byId('model').replaceChildren(...models.map((m) => option(m.id, m.name)));
      showModel();
    }
    if (data.type === 'reset') {
      byId('timeline').replaceChildren();
      byId('patches').replaceChildren();
      byId('approval').hidden = true;
      byId('design').hidden = true;
      byId('accept').hidden = true;
      byId('result').textContent = '';
    }
    if (data.type === 'event') {
      const item = document.createElement('li');
      item.textContent = [data.event, data.node || data.role, data.message].filter(Boolean).join(' · ');
      byId('timeline').append(item);
      if (data.event === 'approval_required') byId('approval').hidden = false;
      if (data.event === 'approval_approved' || data.event === 'approval_rejected' || data.event === 'workflow_completed' || data.event === 'error') {
        byId('approval').hidden = true;
      }
    }
    if (data.type === 'design') byId('design').hidden = false;
    if (data.type === 'proposal') {
      byId('result').textContent = data.summary;
      byId('patches').replaceChildren(...data.paths.map((file, index) => {
        const button = document.createElement('button');
        button.textContent = `Revisar diff: ${file}`;
        button.onclick = () => send('preview', { index });
        return button;
      }));
      byId('accept').hidden = true;
    }
    if (data.type === 'preview') byId('accept').hidden = false;
    if (data.type === 'accepted') byId('accept').hidden = true;
  });
  send('ready');
}());
