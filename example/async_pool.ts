import { EventEmitter } from 'events';

interface Task<T = unknown> {
  id: string;
  fn: () => Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
  priority: number;
  retries: number;
  maxRetries: number;
}

interface PoolOptions {
  concurrency: number;
  maxRetries?: number;
  retryDelay?: number;
}

export class AsyncPool extends EventEmitter {
  private queue: Task[] = [];
  private running = 0;
  private readonly concurrency: number;
  private readonly maxRetries: number;
  private readonly retryDelay: number;

  constructor(options: PoolOptions) {
    super();
    this.concurrency = options.concurrency;
    this.maxRetries = options.maxRetries ?? 3;
    this.retryDelay = options.retryDelay ?? 1000;
  }

  async submit<T>(fn: () => Promise<T>, priority = 0): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      const task: Task<T> = {
        id: crypto.randomUUID(),
        fn,
        resolve: resolve as (value: unknown) => void,
        reject,
        priority,
        retries: 0,
        maxRetries: this.maxRetries,
      };
      this.enqueue(task);
      this.drain();
    });
  }

  private enqueue(task: Task): void {
    // 按优先级插入（高优先级在前）
    const idx = this.queue.findIndex(t => t.priority < task.priority);
    if (idx === -1) {
      this.queue.push(task);
    } else {
      this.queue.splice(idx, 0, task);
    }
  }

  private drain(): void {
    while (this.running < this.concurrency && this.queue.length > 0) {
      const task = this.queue.shift()!;
      this.running++;
      this.execute(task);
    }
  }

  private async execute(task: Task): Promise<void> {
    try {
      const result = await task.fn();
      task.resolve(result);
      this.emit('complete', task.id);
    } catch (err) {
      if (task.retries < task.maxRetries) {
        task.retries++;
        this.emit('retry', task.id, task.retries);
        await this.delay(this.retryDelay * task.retries);
        this.enqueue(task);
      } else {
        task.reject(err);
        this.emit('failed', task.id, err);
      }
    } finally {
      this.running--;
      this.drain();
    }
  }

  private delay(ms: number): Promise<void> {
    return new Promise(r => setTimeout(r, ms));
  }

  get pending(): number {
    return this.queue.length;
  }

  get active(): number {
    return this.running;
  }
}
