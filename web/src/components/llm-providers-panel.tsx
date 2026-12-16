'use client';

import { useServices } from '@/components/services-context';

import { useState } from 'react';

import { Notice, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { message } from '@/application/configuration';
import type { LLMProvider, LLMProviderModel } from '@/domain/configuration';

export function LLMProvidersPanel({ role = 'developer' }: { role?: 'administrator' | 'manager' | 'developer' }) {
  const { configuration } = useServices();
  const { data, error: loadError, reload } = useResource({ kind: 'list', resource: 'llm-providers' });
  const providers = data ?? [];
  const canManage = role === 'administrator' || role === 'manager';
  const [busyId, setBusyId] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [models, setModels] = useState<Record<string, LLMProviderModel[]>>({});
  const [error, setError] = useState('');

  async function toggle(provider: LLMProvider) {
    setBusyId(provider.id); setError('');
    try {
      await configuration.setLLMProviderEnabled(provider.id, !provider.enabled);
      await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusyId(null); }
  }

  async function showModels(provider: LLMProvider) {
    if (openId === provider.id) { setOpenId(null); return; }
    setOpenId(provider.id); setError('');
    if (models[provider.id]) return;
    setBusyId(provider.id);
    try {
      const list = await configuration.providerModels(provider.id);
      setModels((current) => ({ ...current, [provider.id]: list }));
    } catch (reason) { setError(message(reason)); setOpenId(null); }
    finally { setBusyId(null); }
  }

  return (
    <section className="space-y-5" aria-labelledby="llm-providers-title">
      <div>
        <h2 id="llm-providers-title" className="text-xl font-semibold text-slate-950">Proveedores de IA</h2>
        <p className="text-sm text-slate-500">
          Los modelos se eligen en la extensión según los proveedores activos de cada proyecto.
          Ollama y LM Studio son locales y se configuran en la extensión sin pasar por el backend.
        </p>
      </div>
      <Notice error={loadError || error} />
      <Card><CardContent>
        {data === null && !loadError ? <p role="status">Cargando proveedores...</p> : providers.length === 0 ? <p>No hay proveedores disponibles.</p> : (
          <Table>
            <TableHeader><TableRow>
              <TableHead>Proveedor</TableHead><TableHead>Tipo</TableHead><TableHead>Autenticación</TableHead>
              <TableHead>Estado</TableHead><TableHead>Acciones</TableHead>
            </TableRow></TableHeader>
            <TableBody>{providers.map((provider) => (
              <TableRow key={provider.id}>
                <TableCell>
                  <span className="font-medium">{provider.display_name}</span>{' '}
                  {provider.is_local && <Badge variant="outline" className="border-emerald-300 bg-emerald-50 text-emerald-700">Local</Badge>}
                  {openId === provider.id && models[provider.id] && (
                    <ul className="mt-2 max-h-48 overflow-y-auto text-xs text-slate-600">
                      {models[provider.id].length === 0 ? <li>Sin modelos disponibles.</li> :
                        models[provider.id].map((model) => <li key={model.id}><code>{model.id}</code></li>)}
                    </ul>
                  )}
                </TableCell>
                <TableCell><code>{provider.kind}</code></TableCell>
                <TableCell className="text-sm text-slate-600">{provider.auth_type}</TableCell>
                <TableCell>{provider.enabled ? <Badge variant="secondary">Activo</Badge> : <Badge variant="outline">Desactivado</Badge>}</TableCell>
                <TableCell className="space-x-2">
                  <Button size="sm" variant="outline" disabled={busyId === provider.id} onClick={() => showModels(provider)}>
                    {openId === provider.id ? 'Ocultar modelos' : 'Ver modelos'}
                  </Button>
                  {canManage && (
                    <Button size="sm" variant="outline" disabled={busyId === provider.id} onClick={() => toggle(provider)}>
                      {provider.enabled ? 'Desactivar' : 'Activar'}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
      </CardContent></Card>
    </section>
  );
}
