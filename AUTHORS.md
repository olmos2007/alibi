# Author

**Olmos Turaev** ([@olmos2007](https://github.com/olmos2007)) is the author and developer of CONTRANEXIS (formerly ALIBI).

The developer reports that he supplied the original concept, product design, original code examples and documentation materials, and performed independent quality and performance checks alongside AI-assisted testing. According to the developer's revised self-assessment, the architectural contribution is approximately 60% human and 40% AI-assisted, while the contribution to technical solutions is approximately 30% human and 70% AI-assisted. A provisional, illustrative estimate of the overall development contribution is 60% human contribution and 40% combined assistance from Claude (including Claude Code) and ChatGPT. This overall split is not measured or independently verified and does not quantify source-code authorship, lines of code, hours worked, or legal ownership.

- Project idea and problem definition: a local forensic agent that builds a fact graph from case
  documents in a single Relate file and finds temporal, physical and financial contradictions.
- Product requirements: local-only processing, deterministic Cypher rules instead of LLM judgement,
  a demo case of about 30 documents, live upload of new evidence, linking findings to each other,
  a minimal UI, packaging for the Relate by Neo4j Hackathon.
- Design decisions during development, for example: live ingestion, the corroboration rule (now R10),
  repo-relative document paths, merging presence and money-path rules, removing draft documents,
  the evaluation roadmap, the review of rules R1/R4/R6, PDF/DOCX input, CI, holding back facts the
  documents do not support, the model benchmark.
- Development of the code, the demo case and the documents, using an AI coding assistant as a tool
  (see Tools below): setting each development task, iterating on the results, running and checking them.
- Review of every result and the decision on what goes into the repository and the submission.
- Publication of the repository.

## Tools

Python, Relate (`relate-db`), Streamlit, pyvis, plotly, Ollama, GitHub Actions, and AI coding
assistants (Claude, Claude Code and ChatGPT) used during development of code, the demo case and documentation.
Tools are not authors. How AI tools were used is disclosed in [AI_USAGE.md](AI_USAGE.md).

## Own materials outside this repository

Fill in only with material that exists; leave blank otherwise.

| What | Date | Where the evidence is |
|---|---|---|
| First notes / description of the idea | | |
| Own documents or diagrams | | |
| Manual testing / review notes | | |
