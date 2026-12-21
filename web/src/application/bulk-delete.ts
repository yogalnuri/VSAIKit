import { message } from '@/application/configuration';

export async function deleteMultiple<T extends { id: string }>(
  items: readonly T[], remove: (item: T) => Promise<void>, name: (item: T) => string,
) {
  const deleted: string[] = [];
  const failures: { id: string; message: string }[] = [];
  for (const item of items) {
    try {
      await remove(item);
      deleted.push(item.id);
    } catch (reason) {
      failures.push({ id: item.id, message: `${name(item)}: ${message(reason)}` });
    }
  }
  return { deleted, failures };
}
