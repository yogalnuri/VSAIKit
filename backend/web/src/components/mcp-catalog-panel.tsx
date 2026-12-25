'use client';

import { useServices } from '@/components/services-context';

import { useState, type ReactNode } from 'react';
import { Notice, selectClass, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Input } from '@/components/ui/input';
import type { MCPRegistryServer } from '@/domain/configuration';
import { message } from '@/application/configuration';

type Kind = 'local' | 'remote';
export type MCPCatalogGroup = Kind | 'unconfigured' | 'configured';

export function MCPCatalogPanel({ role, disabled, selected, onSelect, onConfigure, query, onQueryChange, children }: {
  role: 'administrator' | 'manager' | 'developer'; disabled: boolean;
  selected: MCPCatalogGroup; onSelect: (group: MCPCatalogGroup) => void;
  onConfigure: (server: MCPRegistryServer, kind: Kind) => void; children: ReactNode;
  query: string; onQueryChange: (query: string) => void;
}) {
  const { configuration } = useServices();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [details, setDetails] = useState<MCPRegistryServer>();
  const catalog = useResource(selected === 'configured' ? null :
    { kind: 'mcp-page', group: selected, page, pageSize, query });
  const status = useResource({ kind: 'mcp-status' });
  const data = catalog.data?.kind === selected && catalog.data.query === query ? catalog.data : null;
  const loading = !catalog.error && (!data || data.page !== page || data.page_size !== pageSize);
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / pageSize));
  const locked = busy || disabled;
  async function refresh() {
    setBusy(true); setError(''); setSuccess('');
    try {
      const result = await configuration.refreshMCP();
      setSuccess(`Registro actualizado: ${result.servers} MCP. No se ha instalado ni ejecutado ningún servidor.`);
      await catalog.reload();
    } catch (reason) { setError(message(reason)); }
    finally { await status.reload(); setBusy(false); }
  }
  return <div className="space-y-4">
    <fieldset className="space-y-3">
      <legend className="mb-2 font-medium">Tipo de servidor MCP</legend>
      <div className="grid gap-3 md:grid-cols-2">
        {(['local', 'remote'] as const).map((kind) => <Card key={kind} className={selected === kind ? 'border-indigo-500 ring-1 ring-indigo-500' : ''}>
          <CardContent className="space-y-3">
            <label className="flex items-center gap-2 font-semibold">
              <input type="radio" name="mcp-catalog-kind" checked={selected === kind} disabled={locked}
                onChange={() => { onSelect(kind); setPage(1); setError(''); setSuccess(''); }} />
              {kind === 'local' ? 'Locales · requieren una aplicación instalada' : 'Remotos · sin instalación local'}
            </label>
            <p className="text-sm text-slate-500">{kind === 'local' ?
              'El registro proporciona paquetes. La aplicación debe instalarse y configurarse en el entorno que ejecuta el MCP.' :
              'Conexión a una URL MCP alojada por el proveedor. Puede requerir autenticación.'}</p>
            {selected === kind && <>
              <p className="text-xs text-slate-500">{status.data?.synced_at ?
                `Última sincronización: ${new Date(status.data.synced_at).toLocaleString()}` : 'Sin sincronizar'}</p>
              {status.data?.last_error && <p className="text-sm text-amber-700">{status.data.last_error}</p>}
            </>}
            {role === 'administrator' && <Button variant="outline" disabled={locked || selected !== kind}
              onClick={() => void refresh()}>Refrescar catálogo MCP</Button>}
          </CardContent>
        </Card>)}
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="radio" name="mcp-catalog-kind"
        checked={selected === 'configured'} disabled={locked} onChange={() => { onSelect('configured'); setError(''); setSuccess(''); }} />
        Servidores configurados y herramientas descubiertas
      </label>
      <label className="flex items-center gap-2 text-sm"><input type="radio" name="mcp-catalog-kind"
        checked={selected === 'unconfigured'} disabled={locked}
        onChange={() => { onSelect('unconfigured'); setPage(1); setError(''); setSuccess(''); }} />
        Sin conexión publicada (solo metadatos)
      </label>
    </fieldset>
    <p className="text-xs text-slate-500">Cambiar de grupo solo lee la BBDD. El refresco descarga los metadatos oficiales de ambos tipos, no ejecuta paquetes ni descubre tools.</p>
    <Notice error={error || status.error || (selected !== 'configured' ? catalog.error : '')}>{success}</Notice>
    <label className="grid gap-2 text-sm font-medium">{selected === 'configured' ? 'Buscar por nombre' : 'Buscar por nombre o identificador'}
        <Input type="search" maxLength={200} value={query} disabled={locked} placeholder="filesystem, github..."
          onChange={(event) => { onQueryChange(event.target.value); setPage(1); }} />
    </label>
    {selected === 'configured' ? children : <Card className="min-w-0"><CardContent className="min-w-0">
      {loading ? <p role="status">Cargando catálogo MCP...</p> : data?.total === 0 ? <p>{query.trim() ?
        'No hay MCP que coincidan con la búsqueda en este grupo.' : 'No hay MCP en este grupo. Refresca el catálogo para importarlos.'}</p> :
        <Table>
          <TableHeader><TableRow><TableHead>Nombre</TableHead><TableHead>Proveedor</TableHead>
            <TableHead>Paquetes / endpoints</TableHead><TableHead>Versión</TableHead><TableHead>Descripción</TableHead>
            <TableHead className="sticky right-0 z-20 border-l bg-card">Acciones</TableHead></TableRow></TableHeader>
          <TableBody>{data?.items.map((server) => <TableRow key={server.id}>
            <TableCell className="min-w-48" style={{ whiteSpace: 'normal' }}>{server.title}
              {!server.is_available && <Badge variant="secondary">Retirado / no disponible</Badge>}</TableCell>
            <TableCell>{server.registry_name.split('/')[0]}</TableCell>
            <TableCell className="max-w-sm" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
              {selected === 'unconfigured' ? 'No publica paquetes ni endpoints' : selected === 'local' ? server.packages.map((pkg, index) => <p key={index}>{pkg.registryType}: {pkg.identifier}{pkg.version ? ` @ ${pkg.version}` : ''}</p>) :
                server.remotes.map((remote, index) => <p key={index}>{remote.type}: {remote.url || 'URL pendiente de configuración'}</p>)}
            </TableCell>
            <TableCell>{server.version}</TableCell>
            <TableCell className="min-w-64 max-w-md" style={{ whiteSpace: 'pre-wrap' }}>{server.description}</TableCell>
            <TableCell className="sticky right-0 z-10 border-l bg-card"><div className="flex flex-col gap-2">
              <Button size="sm" variant="outline" onClick={() => setDetails(server)}>Información</Button>
              {role === 'administrator' && selected !== 'unconfigured' && <Button size="sm" disabled={locked || !server.is_available}
                onClick={() => onConfigure(server, selected)}>Configurar</Button>}
            </div></TableCell>
          </TableRow>)}</TableBody>
        </Table>}
      <nav className="mt-4 flex flex-wrap items-center justify-between gap-3" aria-label="Paginación del catálogo MCP">
        <label className="flex items-center gap-2 text-sm">Por página<select className={selectClass} value={pageSize} disabled={locked}
          onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }}>
          {[10, 25, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}</select></label>
        <p role="status" className="text-sm">{data?.total ?? 0} MCP · Página {page} de {pages}</p>
        <div className="flex gap-2"><Button variant="outline" disabled={locked || loading || page <= 1} onClick={() => setPage(page - 1)}>Anterior</Button>
          <Button variant="outline" disabled={locked || loading || page >= pages} onClick={() => setPage(page + 1)}>Siguiente</Button></div>
      </nav>
      {data && data.total > 0 && data.items.length === 0 && <Button variant="outline" disabled={locked}
        onClick={() => setPage(pages)}>Ir a la última página disponible</Button>}
    </CardContent></Card>}
    <Dialog open={Boolean(details)} onOpenChange={(value) => { if (!value) setDetails(undefined); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader><DialogTitle>{details?.title}</DialogTitle><DialogDescription>Metadatos originales del registro oficial. No equivalen a una instalación ni a permisos de ejecución.</DialogDescription></DialogHeader>
        <pre className="whitespace-pre-wrap break-all text-xs">{JSON.stringify(details?.metadata_json, null, 2)}</pre>
      </DialogContent>
    </Dialog>
  </div>;
}
