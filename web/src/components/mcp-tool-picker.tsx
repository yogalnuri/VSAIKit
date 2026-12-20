'use client';

import { Button } from '@/components/ui/button';
import { ResourceCombo } from '@/components/resource-combo';
import type { MCPServer } from '@/domain/configuration';

export function MCPToolPicker({ servers, ids, tools, onChange, selection = 'checkbox', label = 'Servidores MCP' }: {
  servers: MCPServer[] | null; ids: string[]; tools: Record<string, string[]>;
  selection?: 'checkbox' | 'combo'; label?: string;
  onChange: (ids: string[], tools: Record<string, string[]>) => void;
}) {
  function remove(id: string) {
    const next = { ...tools };
    delete next[id];
    onChange(ids.filter((item) => item !== id), next);
  }
  return <fieldset className="space-y-3 rounded-lg border p-4">
    <legend className="px-1 font-medium">Servidores MCP y herramientas seleccionadas</legend>
    <p className="text-xs text-slate-500">Elige un servidor configurado y después sus tools. Seleccionar un MCP no habilita todas sus herramientas.</p>
    {servers === null && <p role="status">Cargando servidores MCP...</p>}
    {servers?.length === 0 && <p className="text-sm">No hay servidores MCP disponibles. Puedes configurarlos desde MCP servers si los necesitas.</p>}
    {selection === 'combo' && servers && <ResourceCombo label={label}
      items={servers.map((server) => ({ id: server.id, name: `${server.name}${server.is_active ? '' : ' (inactivo)'}` }))}
      ids={ids} onChange={(nextIds) => onChange(nextIds,
        Object.fromEntries(nextIds.map((id) => [id, tools[id] ?? []])))} />}
    {servers?.filter((server) => selection === 'checkbox' || ids.includes(server.id)).map((server) => {
      const selected = ids.includes(server.id);
      const names = tools[server.id] ?? [];
      return <div key={server.id} className="space-y-2 rounded border p-3">
        <label className="flex items-center gap-2 font-medium">
          {selection === 'checkbox' && <input type="checkbox" checked={selected} onChange={(event) => {
            if (event.target.checked) onChange([...ids, server.id], { ...tools, [server.id]: [] });
            else remove(server.id);
          }} />}
          {server.name} · {server.deployment_type ?? (server.transport_type === 'stdio' ? 'local' : 'remote')}
          {!server.is_active && ' (inactivo)'}
        </label>
        {selected && <div className="space-y-2 pl-6">
          {server.enabled_tools_json.map((name) => {
            const tool = server.discovered_tools_json?.find((item) => item.name === name);
            return <label key={name} className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={names.includes(name)} onChange={(event) => onChange(ids, {
                ...tools, [server.id]: event.target.checked ? [...names, name] : names.filter((item) => item !== name),
              })} />
              <span><strong>{name}</strong>{tool?.description && <span className="block text-slate-500">{tool.description}</span>}</span>
            </label>;
          })}
          {server.enabled_tools_json.length === 0 && <p className="text-sm text-amber-700">Sin tools habilitadas. Revisa el servidor y descubre sus herramientas.</p>}
          {names.filter((name) => !server.enabled_tools_json.includes(name)).map((name) => <label key={name} className="flex gap-2 text-sm text-amber-700">
            <input type="checkbox" checked onChange={() => onChange(ids, { ...tools, [server.id]: names.filter((item) => item !== name) })} />
            {name} (ya no habilitada; desmarca para quitarla)
          </label>)}
        </div>}
      </div>;
    })}
    {selection === 'checkbox' && servers && ids.filter((id) => !servers.some((server) => server.id === id)).map((id) => <div key={id} className="flex items-center gap-2 text-sm text-amber-700">
      MCP no disponible: {id}<Button type="button" variant="outline" onClick={() => remove(id)}>Quitar referencia</Button>
    </div>)}
  </fieldset>;
}
