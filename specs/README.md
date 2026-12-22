# Specifications

This folder holds the project's specifications. They are plain Markdown and are not tied to any particular tool or editor.

## Layout

```text
specs/
├── README.md                     This file
├── main/                         Living documents describing the whole project
│   ├── main-spec.md              Requirements and current state of the whole system
│   ├── main-design.md            High-level architecture: current and target
│   ├── known-issues.md           Defects, gaps, and code/spec mismatches
│   ├── decision-log.md           Significant decisions and their reasons
│   └── assumption-log.md         Assumptions and how each is being validated
├── phases/                       One spec per roadmap phase, completed in order
│   ├── phase-1-foundation.md
│   ├── phase-2-audio-analysis.md
│   ├── phase-3-measurement-room-analysis.md
│   ├── phase-4-x32-integration.md
│   ├── phase-4-x32-icd.md        Child document of Phase 4: X32 interface control document
│   ├── phase-4-integration-test-plan.md  Child document of Phase 4: integration test plan
│   ├── phase-5-intelligent-analysis.md
│   └── phase-6-controlled-automation.md
└── features/
    └── <feature_name>/           One folder per detailed feature
        ├── requirements.md
        ├── design.md
        └── tasks.md
```

## Spec types

### Main folder (`main/`)

Five living documents that together describe the whole project as it is now. Each must be kept current in the same change as the code or spec change that affects it. Each has a "Last updated" field in its header and a revision history. The three logs also have a procedure for their use at the top of the file.

#### Main spec (`main/main-spec.md`)

Describes *what* the system does now, plus where it is going.

- It registers every requirement: ID, statement, and status.
- It also holds scope, users, design principles, the roadmap, and open questions.
- Update it in the same change as any code or spec change that affects it (see "Keeping the main spec current").

#### Main design (`main/main-design.md`)

Describes *how* the whole system is organised: the high-level architecture.

- It covers system context, the current (as-built) architecture, the target architecture and its dependency rules, data flow, cross-cutting concerns, deployment, the technology stack, and the gaps between current and target.
- Phase and feature designs add detail within it. If a phase design changes the architecture, update the main design in the same change.
- Update it when modules, layers, interfaces between layers, data flow, external interfaces, deployment, or dependencies change. Also update it when the work of a phase moves the current architecture closer to the target.

#### Known issues (`main/known-issues.md`)

Tracks defects, gaps, and places where the code and specs disagree. It is the only place issues are tracked.

- Each issue has a `KI-N` ID, a description, the requirements it affects, the phase that will fix it (or `Unassigned`), and the date found.
- Closed issues move to the "Closed issues" table with the status `Resolved` or `Won't fix`, plus how they were fixed or why they were accepted.
- Update it in the same change that finds or fixes an issue.

#### Decision log (`main/decision-log.md`)

Records significant decisions: context, the decision, alternatives considered, consequences, and source.

- Each decision has a `D-NN` ID and a status: `Proposed`, `Accepted`, `Superseded by D-NN`, or `Withdrawn`.
- Record decisions that affect requirements, architecture, dependencies, hardware, safety, or process. Skip routine implementation choices.
- Accepted decisions are not edited. A change of direction is a new decision that supersedes the old one.
- When an open question in the main spec is answered, record the answer here and remove the question from the main spec.

#### Assumption log (`main/assumption-log.md`)

Records things the project takes as true but has not fully proven, and tracks how each is validated.

- Each assumption has an `A-NN` ID and a validation status: `Unvalidated`, `In validation`, `Partially validated`, `Validated`, or `Invalidated`.
- Each entry records its basis, its impact if wrong, how to validate it, and dated evidence. The index also shows which phase must validate it and when it was last checked.
- An invalidated assumption must be linked to a known issue or a decision that deals with it, added in the same change.
- Re-check an assumption when the hardware, operating system, or dependencies it depends on change.

### Phase specs (`phases/phase-N-<name>.md`)

There is one phase spec per roadmap phase. Each file has three sections:

1. **Requirements.** The requirement IDs in scope, with acceptance criteria. It also gives entry criteria (what must be true before the phase starts) and exit criteria (what must be true for it to be complete).
2. **Design.** How the phase will be built: modules, interfaces, data, algorithms, and trade-offs.
3. **Tasks.** An ordered checklist of implementation steps. Each step references the requirement IDs it satisfies.

**Phases are implemented in order (D-17).** Do not start Phase N+1 implementation tasks until Phase N's exit criteria are met, unless the project owner explicitly decides otherwise. Record that decision in both phase specs. Spec work (requirements, designs, ICDs, and other documents) may be done for any phase at any time.

### Phase child documents (`phases/phase-N-<topic>.md`)

A phase spec may have child documents for material that belongs to the phase but is too large for its Design section and is not a single feature, such as an interface control document (D-12).

- Name: `phase-N-<topic>.md`, in `phases/`, lowercase with hyphens. Example: `phase-4-x32-icd.md`.
- The phase spec lists each child document in its header and links it from its Design section.
- Child documents follow the same rules as other specs: requirement IDs are registered in the main spec, and the file has a status, a "Last updated" field, and a revision history.

### Feature specs (`features/<feature_name>/`)

Use a feature spec when part of a phase needs more detail than fits comfortably in the phase spec. For example, the X32 OSC reader in Phase 4 might get `features/x32_osc_reader/`.

- The folder name is lowercase with underscores.
- The folder contains `requirements.md`, `design.md`, and `tasks.md`, which follow the same rules as the matching phase-spec sections.
- Every feature belongs to one phase. The phase spec links to the feature folder from its Design section. It also has one task that points to the feature's `tasks.md` instead of copying the feature's tasks.
- A feature's tasks must all be complete before the phase task that points to it is checked off.

## Conventions

### IDs

| Prefix | Used for | Defined in |
| --- | --- | --- |
| `FR-<AREA>-NN`, `NFR-NN` | Requirements | `main/main-spec.md` |
| `P-N` | Design principles | `main/main-spec.md` §4 |
| `OQ-N` | Open questions | `main/main-spec.md` §11 |
| `KI-N` | Known issues | `main/known-issues.md` |
| `D-NN` | Decisions | `main/decision-log.md` |
| `A-NN` | Assumptions | `main/assumption-log.md` |

No ID of any kind is ever renumbered or reused. Specs, tasks, and log entries cite each other by ID.

### Requirement IDs

- Format: `FR-<AREA>-NN` for functional requirements (areas: `SYS`, `AUD`, `FFT`, `MEAS`, `MIX`, `CHAN`, `AI`, `CTL`). Use `NFR-NN` for non-functional ones.
- A new requirement is first registered in the main spec with its ID, statement, and status. Phase and feature specs then refer to that ID and add acceptance criteria.
- Never renumber or reuse an ID. Retire a requirement by setting its status to `Withdrawn`.

### Status values

| Applies to | Values |
| --- | --- |
| Requirement | `Planned`, `Partial`, `Implemented`, `Withdrawn` |
| Spec document | `Stub`, `Draft`, `Approved` |
| Phase or feature | `Not started`, `In progress`, `Complete` |

### Task format

```markdown
- [ ] 2.1 Make the input device selectable (FR-AUD-08, KI-1)
- [x] 2.2 Return level metrics from analyze_microphone (FR-AUD-09)
```

- Phase tasks are numbered `<phase>.<n>`. Feature tasks are numbered `1`, `2`, and so on within their own `tasks.md`.
- Check off a task only when its code is merged and its acceptance criteria have been verified.

### Keeping the main spec current

Update `main/main-spec.md` whenever any of these changes:

- A requirement is added, changed, or withdrawn, or its status changes.
- Entry points or function signatures described in §6 change.
- A phase changes state (update the header and the roadmap table in §10).

When you update it, also update the "Last updated" field in its header and add a row to its revision history.

Changes to modules, layers, data flow, external interfaces, deployment, or dependencies go in `main/main-design.md`, under the same rules.

### Source of truth

When code and spec disagree, one of them has a defect. Record the disagreement in `main/known-issues.md` until it is resolved. Do not quietly change either one to match the other.

### Change history

Every spec file ends with a revision-history table. Add a row whenever its requirements, design, or task list changes.
