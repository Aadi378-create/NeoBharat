import { describe, expect, it, vi } from 'vitest';
import { DemoSubmission } from './demoSubmission';

describe('synthetic demo submission', () => {
  it('never submits a double tap while the first call is pending', async () => {
    const gate = new DemoSubmission();
    let done: (result: any) => void = () => {};
    const api = vi.fn(() => new Promise(resolve => { done = resolve; }));
    const first = gate.run('send', '1', { amount: 8 }, api);
    expect(await gate.run('send', '1', { amount: 8 }, api)).toBeNull();
    expect(api).toHaveBeenCalledTimes(1);
    done({ id: 42 });
    expect(await first).toEqual({ id: 42 });
  });
  it('keeps the same request key if a network reply is lost', async () => {
    const gate = new DemoSubmission();
    const api = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ id: 12 });
    await expect(gate.run('send', '1', { amount: 8 }, api)).rejects.toThrow('confirmation is pending');
    await expect(gate.run('send', '1', { amount: 9 }, api)).rejects.toThrow('Retry that same action');
    expect(await gate.run('send', '1', { amount: 8 }, api)).toEqual({ id: 12 });
    expect(api.mock.calls[0][2]).toEqual(api.mock.calls[1][2]);
  });
});
