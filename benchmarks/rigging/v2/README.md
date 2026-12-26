# Rigging development and release gate

Routine manual fixture approvals stop at rigging v7. Use the approved
models to develop teacher rig edits, dataset filtering, and evaluation.
A weak automated result sends the work back to engineering without a new
manual review batch. The two previously exercised v1 cases are development
diagnostics.

For the next claim that a student adapter can generate usable rigs:

1. Select the checkpoint using development data before running this suite.
   Keep all ten gate families out of generation prompts, exemplar retrieval,
   training, and checkpoint selection.
2. Run the pinned base and selected adapter on the same ten cases using the
   same system prompt, decoding, token budget, and repair policy. Report
   first-pass compilation separately from any repair. A compile failure
   counts as a failed case.
3. A usable rig must compile, look recognizable with the requested parts,
   and pass its listed motion check. Require at least four usable rigs out
   of five in each task kind. Report the base result and any regressions
   on the existing static benchmark. This is a pilot gate, so report the
   small sample and keep broader quality claims out of the model card.
4. Ask for one blind Blockbench review only after the candidate clears
   automated checks on at least four cases of each kind. Review visual
   quality and motion separately. If the gate fails, diagnose the
   failures before asking for another review.

The gate governs a rigging capability claim. Engineering can proceed now.
