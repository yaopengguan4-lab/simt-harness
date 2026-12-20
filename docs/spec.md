# SIMT agent execution model

## 1. Core objects

### Lane

A lane owns one item of data and its lane-local state. A lane does not own an
independent agent loop, prompt history, or program counter.

### Warp

A warp is a fixed-width group of lanes executing one kernel. Width is
configurable; 8, 16, 32, and 64 are the expected simulator widths. The warp
owns:

- one shared program counter;
- uniform state visible to every lane;
- an active mask;
- a divergence stack;
- warp-local shared memory;
- execution metrics.

### Kernel

A kernel is a program written once and executed by every lane. The initial
authoring surface is a Python-embedded DSL. A kernel may contain uniform
control flow, lane-varying predicates, model instructions, tool instructions,
barriers, shuffles, and reductions.

## 2. State classes

| State | Scope | Examples |
| --- | --- | --- |
| Uniform | one value per warp | kernel name, shared instructions, tool schema, policy |
| Lane-local | one value per lane | input item, intermediate verdict, error state |
| Shared | warp-local scratchpad | collected evidence, reduction buffers, cached tool results |
| Global | outside the warp | files, APIs, databases, external side effects |

Uniform state should be materialized once. In a model backend, uniform context
is the natural shared prefix; lane-local context is the suffix that differs.

## 3. Instructions

### `LOAD`

Binds one input value to each lane.

### `MODEL`

Applies one model operation to the active lanes. A production backend may use
batched inference, shared-prefix KV reuse, or structured decoding, but the
kernel sees one vector instruction. Inactive lanes do not issue model work.

### `TOOL`

Applies one tool operation to active lanes. Before execution, the runtime may
coalesce identical or explicitly compatible requests into one physical call and
broadcast the result back to the requesting lanes. Coalescing must be visible
in traces and metrics; it must not silently change side-effect semantics.
Non-idempotent tools require an explicit coalescing policy.

### `BRANCH`

Evaluates a lane-varying predicate and pushes a new active mask. Lanes outside
the mask do not execute instructions in the branch body. Nested branches
intersect masks. Exiting the branch pops the mask and reconverges execution.

Divergence is not free: if both sides of a branch contain work, a strict SIMT
runtime serializes the divergent paths. The simulator records branch events
and masked lane-instructions so this cost can be compared with independent
agent execution.

### `BARRIER`

Marks a reconvergence and synchronization point. In a multi-warp scheduler, a
barrier is also a point where a warp waiting on tools may yield to another
warp.

### `SHUFFLE`

Moves lane values between lanes without going through global memory. This is
the primitive for neighbor comparison, tournament selection, and cross-lane
verification.

### `REDUCE`

Combines lane values into a uniform result or a smaller lane vector. Supported
conceptual operations include collect, sum, min, max, any, all, vote, and
top-k.

## 4. Scheduling

A warp scheduler owns multiple resident warps. When a warp blocks on a model
or tool instruction, the scheduler may issue instructions from another warp.
Scheduling policy is outside the kernel semantics, but traces must expose:

- resident warps;
- active lanes per issued instruction;
- blocked time by instruction type;
- physical model/tool calls after coalescing;
- masked-off lane work.

## 5. Errors

Errors are lane-local by default. A failed lane becomes inactive for dependent
instructions and carries an error value to the next barrier or reduction.
Uniform errors, such as an invalid kernel or unavailable tool schema, fail the
warp. External side effects are never rolled back implicitly; kernels that
need atomicity must use explicit transaction tools.

## 6. Metrics

The minimum metric set is:

- `instructions_issued`
- `lane_instructions`
- `masked_lane_instructions`
- `branch_events`
- `divergent_branch_events`
- `model_vector_instructions`
- `tool_vector_instructions`
- `physical_tool_calls`
- `coalesced_tool_calls`
- `occupancy` = active lane-instructions / possible lane-instructions
- `coalescing_rate` = coalesced tool calls / logical tool calls

These metrics distinguish a SIMT runtime from a renamed parallel-agent pool.
If a workload shows near-zero occupancy and no coalescing or shared-context
benefit, it is not a good SIMT workload.
