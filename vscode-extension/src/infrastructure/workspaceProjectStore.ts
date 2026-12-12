import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import * as path from 'node:path';
import { parseInstallManifest, parseProjectBundle, safeRelativePath } from '../domain/projects';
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
    return {
      bundle: parseProjectBundle(bundle),
      manifest: manifest === undefined ? undefined : parseInstallManifest(manifest),
    };
  }

  async write(files: Record<string, string>): Promise<void> {
    const dir = this.dir();
    for (const [relative, content] of Object.entries(files)) {
      const target = path.join(dir, safeRelativePath(relative));
      await mkdir(path.dirname(target), { recursive: true });
      await writeFile(target, content, 'utf8');
    }
  }

  async clear(): Promise<void> {
    await rm(this.dir(), { recursive: true, force: true });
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
