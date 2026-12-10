### Analyst: draft requirements and questions

Intake example/shop#⁠7 · area **orders** · batch 2

#### Decisions for you

> Decide first: Q-001 (refund method) and the new rule in REQ-002.
>
> Drafted one epic and two stories.

#### Questions

**Q-001** (**blocking** · blocks REQ-003/AC-001 · key: order / no target / refund method)

> Where does the refund go?

- a) Original payment method. **(recommended)**
- b) Store credit.

Recommended: **a**

Answer in a comment as `Q-001: b` (or free text); then comment `/analyst` to continue.

#### Drafts

- **P-1** · **REQ-001** (epic): Order cancellation
- **P-2** · **REQ-002** (story, parent REQ-001): Cancel an unshipped order
- **P-3** · **REQ-003** (story, parent REQ-001): Refund a cancelled order

Each draft follows in its own comment. To judge one item, comment a line `verdict P-1: confirmed` (or `rejected`, `duplicate`, `unclear`) (S-GEN-071).

#### Open assumptions

- **A-001** (order / no target / partial cancellation): Whole orders only.

#### Answers applied

- REQ-002 `assumptions\[A-002\].status` from example/shop#⁠7 comment 1001

---
Staff-Run-Id: 100-1  
Stage: 1 (advisory: comments only) · Model: claude-sonnet-5-5 · Staff commit: 0123456789abcdef0123456789abcdef01234567  
Run: https://github.com/example/shop/actions/runs/100/attempts/1

<!-- staff-items:v1
{"agent":"analyst","area":"orders","drafts":[{"id":"P-1","ref":"REQ-001"},{"id":"P-2","ref":"REQ-002"},{"id":"P-3","ref":"REQ-003"}],"questions":[{"id":"Q-001","kind":"rules","options":[{"label":"a","text":"Original payment method."},{"label":"b","text":"Store credit."}],"recommended":"a"}],"run_id":"100-1","schema":"staff-items:v1","staff_sha":"0123456789abcdef0123456789abcdef01234567"}
-->
