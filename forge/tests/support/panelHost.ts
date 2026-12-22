// Runs the real panel outside Atlassian. UI Kit talks to its host through one object, `__bridge`: it sends the
// rendered tree and asks for the context and for resolver calls. This host answers and presses the buttons.

import { createRequire } from 'node:module';

const { cache } = createRequire(import.meta.url);

interface Element {
  type: string;
  props: Record<string, any>;
  children: Element[];
}

export interface Invocation {
  functionKey: string;
  payload: Record<string, unknown>;
}

let opened = 0;
let current: PanelHost | undefined;

// The bridge package keeps the first `callBridge` it sees, so there is one for all hosts.
Object.assign(globalThis, {
  self: globalThis,
  __bridge: { callBridge: async (command: string, data: any) => current?.handle(command, data) },
});

export class PanelHost {
  readonly invocations: Invocation[] = [];
  private root: Element = { type: 'Root', props: {}, children: [] };

  private readonly issueKey: string;
  private readonly answer: (call: Invocation) => Promise<unknown>;

  private constructor(issueKey: string, answer: (call: Invocation) => Promise<unknown>) {
    this.issueKey = issueKey;
    this.answer = answer;
  }

  handle(command: string, data: any): unknown {
    if (command === 'reconcile') this.root = data.forgeDoc;
    if (command === 'getContext') return { siteUrl: 'https://example.atlassian.net', extension: { issue: { key: this.issueKey } } };
    if (command !== 'invoke') return undefined;
    const call = { functionKey: data.functionKey, payload: data.payload };
    this.invocations.push(call);
    return this.answer(call);
  }

  /** Every call loads a fresh copy of the panel, like opening the issue anew. */
  static async open(issueKey: string, answer: (call: Invocation) => Promise<unknown>): Promise<PanelHost> {
    const host = new PanelHost(issueKey, answer);
    current = host;
    opened += 1;
    for (const file of Object.keys(cache)) if (file.endsWith('index.tsx')) delete cache[file];
    await import(`../../src/frontend/index.tsx?open=${opened}`);
    await host.settle();
    return host;
  }

  async settle(): Promise<void> {
    for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setTimeout(resolve, 1));
  }

  all(type: string): Element[] {
    const found: Element[] = [];
    const walk = (element: Element) => {
      if (element.type === type) found.push(element);
      element.children.forEach(walk);
    };
    walk(this.root);
    return found;
  }

  text(element: Element = this.root): string {
    const own = element.type === 'String' ? String(element.props.text) : typeof element.props.title === 'string' ? `${element.props.title}\n` : '';
    const inside = element.children.map((child) => this.text(child)).join('');
    return own + inside + (['Text', 'Stack', 'Label', 'Lozenge', 'Heading', 'ErrorMessage', 'HelperMessage'].includes(element.type) ? '\n' : '');
  }

  button(label: string): Element {
    const match = [...this.all('LoadingButton'), ...this.all('Button')].find((item) => this.text(item).trim() === label);
    if (!match) throw new Error(`No button "${label}" in:\n${this.text()}`);
    return match;
  }

  /** Presses without waiting for the answer. */
  press(label: string): void {
    const { props } = this.button(label);
    if (props.isDisabled) throw new Error(`"${label}" is disabled`);
    void props.onClick();
  }

  async click(label: string): Promise<void> {
    this.press(label);
    await this.settle();
  }

  async type(value: string): Promise<void> {
    this.all('Textfield')[0]!.props.onChange({ target: { value } });
    await this.settle();
  }

  /** Picks a check by the words in the list. */
  async check(label: string): Promise<void> {
    const { props } = this.all('Select')[0]!;
    props.onChange(props.options.find((option: { label: string }) => option.label === label));
    await this.settle();
  }

  async choose(value: string): Promise<void> {
    this.all('RadioGroup')[0]!.props.onChange({ target: { value } });
    await this.settle();
  }
}
