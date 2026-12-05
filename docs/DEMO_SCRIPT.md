# Demo video

**File:** `docs/demo_voiceover.mp4`, 1:50, 1600×900, English narration. This is the video for the Devpost
submission (the hackathon asks for 1–2 minutes). Devpost takes a YouTube / Vimeo / Youku link, so upload the file
there (unlisted is fine) and paste the link into the submission form.

**How it was made:** the narration lines below were synthesised **offline** with
[Piper TTS](https://github.com/rhasspy/piper), voice `en_US-ljspeech-high` (trained on the public-domain
LJ Speech dataset). The screen was recorded with Playwright, timed so each scene lasts as long as its line, and
the voice was then laid over the video at those timestamps. To narrate it yourself instead, read the same lines
at the same timecodes.

## Timecodes and narration (EN)

| Time | Screen | Narration |
|---|---|---|
| 0:00.4–0:10.5 | Terminal: `ls case_files` — the 30 documents | Forensic evidence is the data you're least allowed to upload: interviews, bank records, access logs. Here are thirty documents from one fraud and data-leak case. |
| 0:11.7–0:23.5 | Terminal: `python -m alibi build`, then `ls -lh case.rl` (420 KB) | Every document becomes people, money, and time-stamped events, each tied to a verbatim quote, and extracted locally, never in the cloud. Relate stores the whole case in one file: case dot R L. |
| 0:24.8–0:39.5 | Terminal: `python -m alibi detect` — 16 findings | Then the language model steps aside. Hard Cypher rules hunt for contradictions: impossible travel, testimony against turnstiles, payments to companies that didn't exist yet, and money moving in circles. Sixteen findings, in milliseconds. |
| 0:41.2–0:53.7 | UI › Findings › R2 "claims to have been in Aurelis Tower at 14:00" — quote + badge line | The head of procurement says he signed the contract in the office at two p.m. The turnstile says his card first entered at fourteen forty-seven. Every finding links to the exact source line. |
| 0:58.1–1:11.6 | UI › Timeline, 02.04.2026 — flight bar and the red-ringed console logins | On the day of the leak, the system administrator's login copies the tariff file while he's flying to Istanbul. The V P N log is in U T C. ALIBI keeps time zones, so his own login from the hotel isn't flagged. |
| 1:12.8–1:22.6 | UI › R9 exfiltration, then Suspects & links › Connect the dots | The USB stick was issued to the head of procurement. And the competitor who got the file paid a company in Dubai, owned by his sister-in-law. That's one shortest-path query. |
| 1:23.9–1:30.7 | Sidebar › Add evidence: upload doc 31, Ingest → re-run rules | New evidence arrives: his personal bank statement. One click merges it into the same graph and re-runs every rule. |
| 1:32.0–1:39.8 | UI › NEW R12 kickback finding with its R11 corroboration list | A new critical finding: money he approved for the shell vendor came back to his own account, and seven earlier findings corroborate it. |
| 1:41.1–1:47.8 | UI › Graph with findings overlay, NEW star | Seventeen findings, each traceable to a line, all in one local file. ALIBI, built on Relate. |

## Русский перевод (для подготовки)

| Время | Текст |
|---|---|
| 0:00.4 | Криминалистические материалы нельзя загружать в облако: допросы, банковские выписки, логи доступа. Вот тридцать документов одного дела о мошенничестве и утечке данных. |
| 0:11.7 | Каждый документ превращается в людей, деньги и события с отметкой времени, каждое — с дословной цитатой; извлечение локальное, никогда не в облаке. Relate хранит всё дело в одном файле case.rl. |
| 0:24.8 | Дальше языковая модель отходит в сторону. Жёсткие Cypher-правила ищут противоречия: невозможные перемещения, показания против турникетов, платежи несуществующим компаниям, деньги по кругу. Шестнадцать находок за миллисекунды. |
| 0:41.2 | Начальник закупок говорит, что подписал договор в офисе в 14:00. Турникет: его карта впервые прошла в 14:47. Каждая находка ведёт к точной строке источника. |
| 0:58.1 | В день утечки логин системного администратора копирует тарифный файл, пока тот летит в Стамбул. VPN-лог в UTC; ALIBI учитывает часовые пояса, поэтому его настоящий вход из отеля не помечен. |
| 1:12.8 | Флешка выдана начальнику закупок. А конкурент, получивший файл, заплатил компании в Дубае, которой владеет его свояченица. Это один запрос кратчайшего пути. |
| 1:23.9 | Приходит новая улика — его личная банковская выписка. Один клик — и она в том же графе, все правила перезапущены. |
| 1:32.0 | Новая критическая находка: деньги, которые он утвердил подставному поставщику, вернулись на его счёт, и её подтверждают семь прежних находок. |
| 1:41.1 | Семнадцать находок, каждая прослеживается до строки, всё в одном локальном файле. ALIBI на Relate. |
