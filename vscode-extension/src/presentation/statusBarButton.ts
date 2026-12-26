import * as vscode from 'vscode';

export function createOpenPanelButton(commandId: string): vscode.StatusBarItem {
  const item = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  item.name = 'Argos';
  item.text = '$(robot) Argos';
  item.tooltip = 'Abrir Argos';
  item.command = commandId;
  item.show();
  return item;
}
