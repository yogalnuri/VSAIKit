export class SSEParser {
  private buffer = '';
  private data: string[] = [];
  private name = '';
  constructor(private readonly onEvent: (name: string, data: string) => void) {}

  private processLine(line: string) {
    if (!line) {
      if (this.data.length) this.onEvent(this.name || 'message', this.data.join('\n'));
      this.data = []; this.name = '';
      return;
    }
    if (line.startsWith(':')) return;
    const colon = line.indexOf(':');
    const field = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'data') this.data.push(value);
    if (field === 'event') this.name = value;
  }

  push(chunk: string, final = false) {
    this.buffer += chunk;
    for (;;) {
      const index = this.buffer.search(/[\r\n]/);
      if (index < 0 || (!final && this.buffer[index] === '\r' && index === this.buffer.length - 1)) break;
      const line = this.buffer.slice(0, index);
      this.buffer = this.buffer.slice(index + (this.buffer[index] === '\r' && this.buffer[index + 1] === '\n' ? 2 : 1));
      this.processLine(line);
    }
    if (final) this.buffer = '';
  }
}
