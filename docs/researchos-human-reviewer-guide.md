# ResearchOS reviewer guide

Work privately from the packet addressed to your enrolled ID. It contains the assigned item, original submission, source status, page text, and any citations. The coordinator supplies the original files in an `evidence` subfolder, named by SHA-256 and extension. Confirm your assignment before reading and keep the packet and your decisions private until the coordinator closes independent review.

## Inspect the evidence

- **Source review.** Open the original file. Verify the publication or origin and reuse permission. Check that the content is readable, complete enough, correctly paginated, suitable for meaningful evaluation, and cleared of inappropriate sensitive material. Check whether its provenance is real or synthetic.
- **Question review.** Read the original wording and expected answer. Open each cited page in the original file. Check each fact against the full passage, including qualifiers, dates, scope, exceptions, and conflicts. Check completeness, citation sufficiency, and whether the available evidence supports the answerability label. For an unanswerable question, verify the absence claim against the assigned sources.
- **Adjudication.** This packet includes both original reviews and the material conflict fields. Check the same evidence and explain your decision in writing. If either reviewer did not explicitly approve this version, return it for revision or reject it.

Edit the matching `.decision.json` template. Set each checklist value based on your own inspection. For question review, enter the answerability you found and `none`, `ambiguous`, or `conflicting` under `ambiguity`. Record material issues under `findings`, using `expected_facts`, `pages`, `qualifiers`, `unsupported_claims`, `evidence`, `classification`, or `other`. Use comments for additional context. Choose `approved`, `rejected`, or `needs_revision`. A rejection or revision request requires a reason.

With your locally held key and the project’s Python environment, run this from `backend`. The originals directory is the parent of the `evidence` folder. The command checks the submitted originals’ hashes before signing approval and asks you to type the displayed decision and revision.

```powershell
..\.venv\Scripts\python.exe -m app.evaluation.human_review sign-review `
  --packet $packetPath --decision $decisionPath --originals $privateFolder `
  --key $yourPrivateKey --out $newSignedEnvelopePath
```

Return only the signed envelope to the coordinator through the approved private channel. If the question or source needs correction, record the issue against the current revision. The next revision receives a new packet.
