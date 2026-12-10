<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Development evidence and benchmark archive

These files are **not startup instructions** and are not prerequisites for the
hackathon submission. Use the main README Quick start and the bundled case.rl.

| Location | Meaning |
|---|---|
| [data/benchmarks](../data/benchmarks/) | Historical build logs and measurement evidence, including failures |
| [data/extracted](../data/extracted/) | Stored model outputs, separated by model/prompt |
| [reports](../reports/) | Historical technical audits, integrity reports and test manifests |
| [AUDIT_FINDINGS.md](../AUDIT_FINDINGS.md) | Known limitations, findings and remediation history |
| [AI_USAGE.md](../AI_USAGE.md) | AI assistance and tooling disclosure |

A file named `build_llama3.1_8b_p2db7c2f4_run47740913079_failed.log` is an
explicitly unsuccessful historical attempt, not a current startup error.
The README's benchmark tables distinguish reference extraction and live
model measurements. Do not treat reference-demo findings as live AI recall.

These records are retained rather than deleted or selectively hidden.
Experimental branches are not part of the submitted working version.
