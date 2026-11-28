# GenoLOM M7.2 — AI domain review draft (2026-11-28)

This package contains an **AI-proposed Chapter 1 domain core**, not a human-approved pool.

Files:
- `GenoLOM_M72_AI_Curated_Domain_Review_v1.xlsx`: all 121 labels, source evidence, 17 unmapped glossary concepts, 14 headings, QA notes, and 27 suggested core labels.
- `GenoLOM_M72_AI_Draft_Core_27.csv`: 27 labels with reasoning and source LO evidence.
- `GenoLOM_M72_AI_Draft_Core_27.txt`: sorted canonical labels, newline terminated.
- `GenoLOM_M72_AI_Domain_Draft_v1.json`: **DRAFT** manifest, intentionally rejected by the approved-pool loader.
- `M72_verify_AI_domain_draft.py`: read-only on-Mac ontology and benchmark validation.

Suggested install (from the backend root):

```bash
mkdir -p reviews/m72_domain
unzip -n ~/Downloads/GenoLOM_M72_AI_Curated_Review_Package_v1.zip -d reviews/m72_domain/
PYTHONPATH=src python reviews/m72_domain/M72_verify_AI_domain_draft.py \
  reviews/m72_domain/GenoLOM_M72_AI_Domain_Draft_v1.json
```

**Do not rename the draft to `domain_core_approved.json`, set `approval_status=APPROVED`, or add invented reviewer details.**
Before a Condition C pilot, an actual authorized reviewer must sign off on the exact list and evidence, and the official approved manifest must be produced using that genuine review record.

Research interpretation:
- Total proposed core: **27**
- Proposed concepts not already in the frozen 118-topic T_G0: **0**
- Therefore this draft can test keyword redistribution, but its mutation operator cannot introduce concepts outside T_G0.
- The 17 unmapped, source-defined glossary terms cannot be equated with lexical CSO neighbors without semantic validation.
- Historical G0 mapping noise is disclosed, not retrospectively rewritten.

Draft labels SHA-256 (newline-terminated, UTF-8):
`06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb`
