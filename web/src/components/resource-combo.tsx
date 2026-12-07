'use client';

import { Field, selectClass } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';

export function ResourceCombo({ label, items, ids, onChange }: {
  label: string; items: { id: string; name: string }[]; ids: string[]; onChange: (ids: string[]) => void;
}) {
  const available = items.filter((item) => !ids.includes(item.id));
  return <div className="space-y-2 rounded-lg border p-4">
    <Field label={label}>
      <select className={selectClass} value="" disabled={available.length === 0}
        onChange={(event) => { if (event.target.value) onChange([...ids, event.target.value]); }}>
        <option value="">{available.length ? 'Selecciona un recurso para añadirlo' : 'No hay más recursos disponibles'}</option>
        {available.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </Field>
    <ul className="flex flex-wrap gap-2" aria-label={`${label}: seleccionados`}>
      {ids.map((id) => {
        const item = items.find((item) => item.id === id);
        const name = item?.name ?? `Recurso no disponible: ${id}`;
        return <li key={id} className={`flex items-center gap-2 rounded border px-2 py-1 text-sm ${item ? '' : 'text-amber-700'}`}>
          <span>{name}</span>
          <Button type="button" size="sm" variant="outline" aria-label={`Quitar ${name} de ${label}`}
            onClick={() => onChange(ids.filter((selected) => selected !== id))}>Quitar</Button>
        </li>;
      })}
    </ul>
  </div>;
}
