import * as path from 'node:path';
import { FilePatch } from '../domain/types';

export function resolvePatchPath(root: string, filePath: string): string {
  if (!filePath || path.isAbsolute(filePath) || path.win32.isAbsolute(filePath) ||
      filePath.split(/[\\/]/).some((part) => part === '..' || part === '')) {
    throw new Error('El parche debe indicar una ruta relativa dentro del workspace.');
  }
  const resolved = path.resolve(root, filePath);
  const relative = path.relative(root, resolved);
  if (!relative || relative.startsWith('..' + path.sep) || relative === '..' || path.isAbsolute(relative)) {
    throw new Error('La ruta del parche está fuera del workspace.');
  }
  return resolved;
}

export function applyPatchText(original: string, patch: FilePatch): string {
  if (patch.is_new_file) {
    if (patch.search_block) throw new Error('Un archivo nuevo no puede tener un bloque de búsqueda.');
    return patch.replace_block;
  }
  if (!patch.search_block) throw new Error('El bloque de búsqueda no puede estar vacío.');
  const index = original.indexOf(patch.search_block);
  if (index < 0) throw new Error('El bloque de búsqueda no existe en el archivo.');
  if (original.indexOf(patch.search_block, index + 1) >= 0) {
    throw new Error('El bloque de búsqueda aparece varias veces; no se puede aplicar de forma segura.');
  }
  return original.slice(0, index) + patch.replace_block + original.slice(index + patch.search_block.length);
}
