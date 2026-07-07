# LLM Usage Statement

This project was designed, organized, reviewed, and finalized by the author.
The main project idea, system scope, runtime abstraction, workload choice, and
evaluation criteria follow the assignment requirements and the author's own
understanding of the CoAgent paper.

An LLM was used only as an auxiliary tool in a few limited places:

- summarizing and cross-checking key concepts from the CoAgent paper, such as
  MTPO, footprint-declared tools, stale reads, and saga-style inverse actions;
- suggesting possible code organization and documentation wording;
- providing candidate snippets for small helper code, tests, and plotting
  scripts, which were then manually reviewed and adjusted;
- helping inspect suspicious cases during debugging, especially undo/replay
  behavior and benchmark output interpretation.

The submitted version was manually checked through tests, benchmark results,
and report review. The author is responsible for the final design decisions,
including:

- using `logical_order` as the predetermined serial reference;
- representing shared resources as versioned `kv:<key>` and `file:<path>`;
- recording read/write footprints at the tool boundary;
- restoring old values while still advancing versions during undo;
- replaying semantic tools so repaired executions recompute from current state.

## Manual Review Points

Before submission, the following points were explicitly checked:

1. Undo correctness: write tools capture before snapshots and restore the old
   value without rolling versions backward.
2. Conflict detection: the prototype checks read-write stale-read conflicts,
   not only write-write conflicts.
3. Replay semantics: replay uses the original tool name and arguments, but
   recomputes from the repaired workspace instead of repeating stale literal
   outputs.
4. Footprint consistency: each tool's actual resource reads/writes are
   consistent with the recorded `read_set` and `write_set`.
5. Benchmark validity: `uncontrolled` diverges from `serial`, while `coagent`
   matches the serial final-state hash on all included workloads.

## Risks And Corrections Considered

1. A naive implementation could replay a stale value, for example writing
   `order_total=300` again. The final version uses `kv_compute_total(...)` so
   replay recomputes from the current price.
2. A naive undo could restore the old version number. The final version restores
   the old value but increments the current version, leaving an auditable trace.
3. A naive detector could focus only on write-write conflicts. The included
   anomaly is read-write: a later-order call read a value before an earlier
   logical-order write became visible.
