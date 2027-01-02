<!-- CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment variables and file formats keep the old name for compatibility. -->

# Security policy

Community is an MIT-licensed research/contest application, not a certified production forensic system. Report suspected vulnerabilities privately using GitHub private vulnerability reporting if enabled, otherwise contact the owner through https://github.com/olmos2007 without posting secrets or customer documents. Include affected version, impact and minimal non-sensitive evidence. Do not access other people's systems or data. No response-time SLA or bug bounty is promised.

Run locally with least privilege; use synthetic/authorized files, restrict access to case files and backups, and treat findings as investigative leads. `python -m alibi lock CASE` encrypts a case and its backup with a password (`age` format); an open case file is not encrypted, only readable by its owner on Linux and macOS, and on Windows protected by the folder it is in. Locking does not erase old blocks of a disk, and a lost password cannot be recovered. Facts a person enters carry the name that person typed: there are no accounts, and nothing proves who sat at the computer. The audit trail shows changes made without recomputing its hashes; whoever can write the file can also recompute them. Review dependencies and verify trusted release signatures when available. Never commit credentials or real customer data. Public MIT permissions are unchanged.

Pictures and scanned pages are opened by Pillow and read by Tesseract, a separate program of this computer, if it is installed. A page over 60 million points is refused and each reading stops after 120 seconds, but neither program is isolated from the rest of the computer: read scans of unknown origin under a separate account, or switch recognition off with `ALIBI_SCANS=off`.

Owner: enable 2FA, restricted branch rules, private reporting and available secret scanning in GitHub Settings. CODEOWNERS alone does not enforce reviews; these account settings are not asserted to be active.
