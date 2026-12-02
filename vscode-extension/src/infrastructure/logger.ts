export class ExtensionLogger {
  private static instance: ExtensionLogger;

  private constructor() {}

  static getInstance(): ExtensionLogger {
    if (!ExtensionLogger.instance) ExtensionLogger.instance = new ExtensionLogger();
    return ExtensionLogger.instance;
  }

  info(message: string): void {
    console.log(`[${new Date().toISOString()}] [INFO] ${message}`);
  }

  error(message: string): void {
    console.log(`[${new Date().toISOString()}] [ERROR] ${message}`);
  }
}
