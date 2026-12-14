import * as vscode from 'vscode';

export function createOpenPanelButton(commandId: string): vscode.StatusBarItem {
  const item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  item.name = 'AI Delivery';
  item.text = '$(robot) AI Delivery';
  item.tooltip = 'Abrir AI Delivery Control Plane';
  item.command = commandId;
  item.show();
  return item;
}
