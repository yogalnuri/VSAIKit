export class ExtensionLogger {
  private static instance: ExtensionLogger;

  private constructor() {}

  static getInstance(): ExtensionLogger {
    if (!ExtensionLogger.instance) ExtensionLogger.instance = new ExtensionLogger();
    return ExtensionLogger.instance;
  }

  info(message: string): void {
    // eslint-disable-next-line no-console -- the logger is the single console sink
    console.log(`[${new Date().toISOString()}] [INFO] ${message}`);
  }

  error(message: string): void {
    // eslint-disable-next-line no-console -- the logger is the single console sink
    console.log(`[${new Date().toISOString()}] [ERROR] ${message}`);
  }
}
