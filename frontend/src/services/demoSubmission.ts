/** Replay-safe single-flight wrapper for synthetic demo ledger actions. */
export type DemoIntent = Record<string, string | number>;
type Pending = { id: string; key: string; kind: string; payload: DemoIntent; fingerprint: string; busy: boolean };
type Submit = (id: string, payload: DemoIntent, key: string) => Promise<any>;

export class DemoSubmission {
  pending: Pending | null = null;

  async run(kind: string, id: string | number, payload: DemoIntent, submit: Submit) {
    const previous = this.pending;
    if (previous?.busy) return null;
    const fingerprint = JSON.stringify([kind, String(id), Object.entries(payload).sort(([a], [b]) => a.localeCompare(b))]);
    if (previous && previous.fingerprint !== fingerprint) {
      throw new Error('A previous synthetic transaction could not be confirmed. Retry that same action first.');
    }
    const op = previous ?? {
      id: String(id), key: crypto.randomUUID(), kind, payload, fingerprint, busy: false
    };
    this.pending = op;
    op.busy = true;
    try {
      const record = await submit(op.id, op.payload, op.key);
      this.pending = null;
      return record;
    } catch (error) {
      const status = typeof error === 'object' && error !== null && 'status' in error ? Number(error.status) : 0;
      // An initial, certain rejection before a record was accepted can be corrected.
      // A retry may be reconciling an earlier successful action, so do not lose its key.
      if (!previous && status >= 400 && status < 500 && ![408, 409, 429].includes(status)) {
        this.pending = null;
        throw error;
      }
      throw new Error('Synthetic transaction confirmation is pending. Retry this same action; it will not create a duplicate.');
    } finally {
      op.busy = false;
    }
  }
}
