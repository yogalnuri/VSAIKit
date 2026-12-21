'use client';

import { Button } from '@/components/ui/button';

export function BulkSelection({ visibleIds, selected, onChange, onDelete, disabled }: {
  visibleIds: string[]; selected: string[]; onChange: (ids: string[]) => void;
  onDelete: () => void; disabled: boolean;
}) {
  const allVisible = visibleIds.length > 0 && visibleIds.every((id) => selected.includes(id));
  return <div className="flex flex-wrap items-center gap-3">
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={allVisible} disabled={disabled || visibleIds.length === 0}
        onChange={() => onChange(allVisible
          ? selected.filter((id) => !visibleIds.includes(id))
          : [...new Set([...selected, ...visibleIds])])} />
      Seleccionar todos los visibles
    </label>
    <Button variant="destructive" disabled={disabled || selected.length === 0} onClick={onDelete}>
      Eliminar seleccionados ({selected.length})
    </Button>
  </div>;
}
