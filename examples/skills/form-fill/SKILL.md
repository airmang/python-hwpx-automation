---
name: form-fill
description: Use this workflow when filling an existing HWPX across native fields, labeled cells, canonical paths, and body anchors through one analyzed, atomic, and verified mixed-form transaction.
---

# Form Fill

Use this workflow when a government, school, or public-sector form already exists and approved values must be applied across mixed locator types with minimal drift.

## Tool Order

1. Keep the approved source immutable and choose a distinct output path.
2. Read visible structure with `list_form_fields`, `get_document_outline`, `get_paragraphs_text`, and `get_table_map`.
3. Build one strict `hwpx.mixed-form-plan/v1` with the required `nativeField`, `labelCell`, `canonicalPath`, and `bodyAnchor` operations.
4. Call `analyze_form_fill(plan=...)` with `dryRun: true`. Stop and ask when a locator is ambiguous or missing; nothing is written yet.
5. Call `apply_form_fill(plan=compiledPlan)` and review `semanticDiff`. The answer says `dryRun: true` and **no output file exists**: it is a rehearsal, never the delivery.
6. After approval, analyze the same operations again with `dryRun: false`, a new `idempotencyKey` and the current source revision as `expectedRevision`, then call `apply_form_fill(plan=compiledPlan)` once. Deliver only when `ok: true`, `dryRun: false` and `verificationReceipt.committed: true`.
7. Call `verify_form_fill(plan=compiledPlan, expected_output_revision=...)` with the `documentRevision` of that commit, not of the rehearsal.
8. Keep `apply_evalplan_fill` as the dedicated evaluation-plan route and `compose_exam` as the separate exam route.
9. Use `fill_form_field`, `batch_replace`, or `set_table_cell_text` only for narrow retained compatibility cases.

## Smallest Plan: One Labeled Cell

```json
{
  "plan": {
    "schemaVersion": "hwpx.mixed-form-plan/v1",
    "source": "form.hwpx",
    "output": "form-filled.hwpx",
    "expectedRevision": "sha256:<revision of form.hwpx from get_document_map>",
    "idempotencyKey": null,
    "dryRun": true,
    "overwrite": false,
    "quality": "transparent",
    "verificationRequirements": ["package", "reopen", "openSafety", "semanticDiff", "bytePreservation"],
    "operations": [
      {
        "operationId": "department",
        "target": {
          "kind": "labelCell",
          "sectionPath": "/section[1]",
          "tableIndex": 0,
          "cellAnchor": {"label": "담당 부서", "direction": "right"}
        },
        "value": "교육연구부"
      }
    ]
  }
}
```

For the commit, change only `dryRun` to `false` and `idempotencyKey` to a new string such as `"department-2027-01"`, and analyze again.

- Retrying the **same commit** (the answer was lost): send the same compiled plan with the same key. It is replayed, not written twice.
- A **new piece of work** or a changed source: take the new revision, use a new key, analyze again. A revision mismatch is never fixed by editing the compiled plan.

## What Each Check Proves

| Answer | Means |
| --- | --- |
| `dryRun: true` | Rehearsed only. No file. |
| `verificationReceipt.committed: true` | The file is written and passed package, reopen and byte-preservation checks. |
| `verify_form_fill` `status: structurally-verified` | The values are in that file. Nobody has looked at the page. |
| `verify_form_fill` `status: verified` | Hancom also rendered that exact revision. |
| `warnings` naming `SmallTextWarning` | A value takes a size under 8pt from the cell it goes to. Look before handing over. |

Report the page look as unchecked unless the status is `verified`.

## Minimize Layout Drift

- Keep table shapes unchanged unless the compiled plan explicitly permits a structural operation.
- Prefer existing fields and anchors instead of inserting paragraphs.
- Block on ambiguous or multi-match locators rather than selecting the first result.
- Require open-safety, byte-preservation, reopen, and privacy evidence before handoff.

## When To Inspect Package Parts

- The same visible label appears in multiple places and analysis cannot choose uniquely.
- The form contains unsupported drawing objects or opaque package structures.
- The canonical locator evidence is insufficient to authorize a write.

## Honest Limitations

- The canonical mixed-form route does not replace the dedicated evaluation-plan or exam workflows.
- Complex seals or unsupported drawings still require their dedicated tools or manual review.
- The source and output must remain distinct; never treat an in-place compatibility edit as the canonical transaction.
