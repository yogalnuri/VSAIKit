import * as vscode from 'vscode';

export const activityBarViewId = 'argosAgents.entry';

// VS Code opens a primary side bar for activity bar icons, so the entry view hands control to the
// editor: showing the view runs the open command and then closes the side bar again.
export function registerActivityBarEntry(
  openCommandId: string,
  logger: { error(message: string): void }
): vscode.Disposable {
  const provider: vscode.TreeDataProvider<never> = {
    getTreeItem: () => {
      throw new Error('La vista de entrada no tiene elementos.');
    },
    getChildren: () => [],
  };
  const view = vscode.window.createTreeView(activityBarViewId, {
    treeDataProvider: provider,
    showCollapseAll: false,
  });
  const visibility = view.onDidChangeVisibility(async (event) => {
    if (!event.visible) return;
    try {
      await vscode.commands.executeCommand(openCommandId);
    } catch (error) {
      logger.error(
        `AI Delivery: no se pudo abrir el panel desde la barra de actividad: ${String(error)}`
      );
      void vscode.window.showErrorMessage('No se pudo abrir AI Delivery Control Plane.');
    } finally {
      await vscode.commands.executeCommand('workbench.action.closeSidebar');
    }
  });
  return vscode.Disposable.from(view, visibility);
}
