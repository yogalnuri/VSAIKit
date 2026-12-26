import { randomUUID } from 'node:crypto';
import { lstat, mkdir, open, readFile, realpath, rename, rm } from 'node:fs/promises';
import * as path from 'node:path';
import {
  parseApprovals,
  parseInstallManifest,
  parseProjectBundle,
  responseDirectory,
  safeRelativePath,
} from '../domain/projects';
import type { ProjectStore, StoredProject } from '../application/projects';

const STORE_DIR = '.argos';

/** Keeps the downloaded bundle and install state under `<workspace>/.argos`. */
export class WorkspaceProjectStore implements ProjectStore {
  constructor(private readonly workspaceRoot: () => string | undefined) {}

  async load(): Promise<StoredProject | undefined> {
    // Without a folder nothing can be installed, so listing projects still works.
    if (!this.workspaceRoot()) return undefined;
    const dir = this.dir();
    const bundle = await readJson(path.join(dir, 'bundle.json'));
    if (bundle === undefined) return undefined;
    const manifest = await readJson(path.join(dir, 'manifest.json'));
    const approvals = await readJson(path.join(dir, 'approvals.json'));
    return {
      bundle: parseProjectBundle(bundle),
      manifest: manifest === undefined ? undefined : parseInstallManifest(manifest),
      approved: parseApprovals(approvals),
    };
  }

  async write(files: Record<string, string>): Promise<void> {
    const root = this.workspaceRoot();
    if (!root) throw new Error('Abre una carpeta de proyecto en VS Code.');
    const resolvedRoot = await realpath(root);
    for (const [relative, content] of Object.entries(files)) {
      const segments = safeRelativePath(relative).split('/');
      const filename = segments.pop()!;
      let dir = resolvedRoot;
      for (const segment of [STORE_DIR, ...segments]) {
        dir = path.join(dir, segment);
        try {
          await mkdir(dir);
        } catch (error) {
          if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
        }
        const info = await lstat(dir);
        if (info.isSymbolicLink() || !info.isDirectory()) {
          throw new Error('La carpeta .argos no puede atravesar enlaces simbólicos.');
        }
      }
      const target = path.join(dir, filename);
      const temporary = path.join(dir, `.argos-${randomUUID()}.tmp`);
      const file = await open(temporary, 'wx', 0o600);
      try {
        try {
          await file.writeFile(content, 'utf8');
        } finally {
          await file.close();
        }
        await rename(temporary, target);
      } finally {
        await rm(temporary, { force: true });
      }
    }
  }

  async clear(): Promise<void> {
    await rm(this.dir(), { recursive: true, force: true });
  }

  async writeResponse(directory: string, agentId: string, content: string): Promise<string> {
    if (!/^[A-Za-z0-9_-]+$/.test(agentId)) throw new Error('Identificador de agente no válido.');
    const root = this.workspaceRoot();
    if (!root) throw new Error('Abre una carpeta de proyecto en VS Code.');
    const resolvedRoot = await realpath(root);
    let targetDir = resolvedRoot;
    const normalized = responseDirectory(directory);
    if (!normalized) throw new Error('Configura la carpeta de respuestas Markdown.');
    for (const segment of normalized.split('/')) {
      targetDir = path.join(targetDir, segment);
      try {
        await mkdir(targetDir);
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
      }
      const info = await lstat(targetDir);
      if (info.isSymbolicLink() || !info.isDirectory()) {
        throw new Error('La carpeta de respuestas no puede atravesar enlaces simbólicos.');
      }
      const resolved = await realpath(targetDir);
      const relative = path.relative(resolvedRoot, resolved);
      if (relative.startsWith('..' + path.sep) || relative === '..' || path.isAbsolute(relative)) {
        throw new Error('La carpeta de respuestas debe estar dentro del proyecto.');
      }
    }
    for (let version = 1; version <= 100000; version++) {
      const filename = `respuesta-${agentId}.v${version}.md`;
      let file;
      try {
        file = await open(path.join(targetDir, filename), 'wx');
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'EEXIST') continue;
        throw error;
      }
      try {
        await file.writeFile(content, 'utf8');
      } catch (error) {
        throw new Error(
          `No se pudo guardar la respuesta; el archivo ${filename} puede estar incompleto.`,
          { cause: error }
        );
      } finally {
        await file.close();
      }
      return path.join(normalized, filename);
    }
    throw new Error('Se ha alcanzado el límite de versiones de respuesta.');
  }

  private dir(): string {
    const root = this.workspaceRoot();
    if (!root) throw new Error('Abre una carpeta de proyecto en VS Code.');
    return path.join(root, STORE_DIR);
  }
}

async function readJson(file: string): Promise<unknown | undefined> {
  let text: string;
  try {
    text = await readFile(file, 'utf8');
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return undefined;
    throw error;
  }
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(
      `El archivo ${path.basename(file)} de .argos está dañado; elimina el proyecto y vuelve a descargarlo.`
    );
  }
}
