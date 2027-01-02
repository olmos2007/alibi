<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Commands behind the published numbers

Python 3.12 to 3.14, `python -m pip install -r requirements.txt`, in the root of the repository. No model and no internet
are needed for anything here. Times are from 4 CPU cores.

| What | Command | Result |
|---|---|---|
| All tests | `python -m pytest -q` | 1590 passed, 1 skipped, about 1.5 min on 3 workers (`-n 3`); without Tesseract one more test is skipped |
| The bundled case | `python -m alibi build --source ground_truth`, `python -m alibi detect` | 16 findings |
| The same, read by code | `python -m alibi eval --source code` | 95 of 99 events, 15 more, 16 of 16 findings |
| `clinic`, read by code | `python -m alibi eval --source code --cases unseen_cases/clinic/documents --reference unseen_cases/clinic/reference.json --expected unseen_cases/clinic/expected.json --settings unseen_cases/clinic/case_settings.json` | 56 of 56 events, 12 of 12 findings |
| `silk`, the one run | the same with `silk`, **at commit `cdc3c17`** | [`unseen_silk_first_run.json`](unseen_silk_first_run.json) |
| Five batches of unfamiliar papers | `python -m pytest -q tests/test_invented_papers.py` | what is read now; the first-try figures (D48) came from the commits before each batch |
| Errors the checks must catch | `python -m alibi selftest` | 33 of 33 |
| Attacks through the import path | `python -m alibi adversarial` | 0 of 17 planted facts admitted |

A case from start to end: [`e2e_run.log`](e2e_run.log). It copies `unseen_cases/clinic/documents` and its `case_settings.json` into a
folder `papers`, builds, runs the rules, checks the file, adds a document that is already there (nothing changes), adds a
changed version of another (its old facts are replaced), checks again and prints the report.

Not reproduced by these commands: the runs of local models (`data/benchmarks/`, and qwen2.5:7b on `clinic`, 1 h 45 min); they
need Ollama and the model, and a model does not answer the same way every time.
