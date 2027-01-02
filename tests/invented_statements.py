# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""Interviews and written statements invented for the three invented cases (tests/invented_cases.py), in English, Russian and
Uzbek, each with what is read of it: (text, facts, lines left to a person). What each says was written out by hand before
the reader was tried on it, and the facts below were compared with that. Notation: 'KIND month-day hour±minutes people @place contract'."""

SCHOOL = {
    "talk01": ("""SUHBAT BAYONNOMASI                                   2026-yil 21-sentabr, 10:30
So'ralgan shaxs: Tursunov Baxrom Ilhomovich, maktab direktori
Suhbatni o'tkazdi: D. Yusupov, tashqi auditor
Joy: 4-sonli sport maktabi, direktor xonasi

S: DS-9/26 shartnomasi qachon va qayerda imzolangan?
J: 25-avgust kuni soat 15:30 da, maktabda. Nigora Saidovna bilan birga imzoladik.

S: U sizga kim bo'ladi?
J: Hech kim. Qarindosh emasmiz, uni shartnoma kuni birinchi marta ko'rdim.

S: 12-sentabrdan 16-sentabrgacha qayerda edingiz?
J: Shu yerda, Samarqandda. 13-sentabr kuni soat 10:00 da maktabda o'qituvchilar bilan yig'ilish o'tkazdim.

S: 14-sentabr kuni ishdan qachon ketdingiz?
J: Taxminan soat oltilarda.

S: «Delfin Servis»da ulushingiz bormi?
J: Yo'q. Mening u yerda hech qanday ulushim yo'q.
""", [
        'SIGNATURE 08-25 15:30 Tursunov+Tursunova DS-9/26',
        'DENIAL RELATED_TO Tursunova',
        'MEETING 09-13 10:00 Tursunov',
        'DEPARTURE 09-14 18:00±30 Tursunov',
        'DENIAL OWNS Delfin Servis LLC',
    ], []),
    "talk02": ("""ПИСЬМЕННОЕ ОБЪЯСНЕНИЕ

Я, Турсунова Нигора Саидовна, 1987 года рождения, проживающая в г. Самарканде, сообщаю следующее.

С 2026 года я руковожу ООО «Дельфин Сервис». Договор DS-9/26 я подписала 26 августа 2026 года
около шести вечера дома, директор школы привёз его сам. Ни в школе, ни у нотариуса я в тот день
не была.

13 сентября 2026 года в 11:20 я была в Батуми с мужем, мы жили в гостинице Grand Hotel Batumi.

Бахром Турсунов - мой муж, я этого не скрываю.

22.09.2026                                   Турсунова Н. С.
""", [
        'SIGNATURE 08-26 18:00±30 Tursunova DS-9/26',
        'ADMISSION 09-22 12:00±720 Tursunov',
    ], [9]),
    "talk03": ("""NOTES OF A CONVERSATION
Person interviewed: Lola Karimova, accountant (LK)
Interviewer: D. Yusupov (DY)
Date: 22 September 2026, 14:00-14:40. Room 12, Sports School No. 4

LK prepared the payment to Delfin Servis herself. The director signed the contract before she saw it.

On 31 August she went up to the director's office at about four in the afternoon and he approved the
payment on the spot.

On 14 September LK arrived at school at ten past eight and did not leave the building before 17:40.
She was told by the guard that the director had left at 12:30 and had not come back.

Around midday on 14 September she saw Bekzod Tursunov at the school gate, talking to the guard.

She does not know Jasur Xolmatov and has never met him. She has no shares in any company.

DY asked who else had the director's password. LK said she did not know.
""", [
        'ARRIVAL 09-14 08:10±15 Karimova @school',
        'SIGHTING 09-14 12:00±30 Karimova+Tursunov @school',
        'DENIAL RELATED_TO Xolmatov',
    ], [8, 11, 12, 16]),
    "talk04": ("""ПРОТОКОЛ ОПРОСА СВИДЕТЕЛЯ
Дата: 23.09.2026, начало в 09:15
Свидетель: Холматов Жасур, соучредитель ООО «Дельфин Сервис»
Опросил: Д. Юсупов

Вопрос: Вы были у нотариуса 13 сентября?
Ответ: Да, в начале первого, с Бахромом Турсуновым. Он пришёл раньше меня, минут на сорок.

Вопрос: Во сколько вы оттуда ушли?
Ответ: Где-то в час дня.

Вопрос: Когда вы последний раз видели Турсунову Нигору?
Ответ: 5 сентября 2026 г. мы встречались с ней в бассейне «Дельфин», в половине восьмого вечера.

Вопрос: Вы являетесь директором «Дельфин Сервис»?
Ответ: Нет, никогда им не был. У меня только доля.

Вопрос: Кто предложил поднять цену договора?
Ответ: Не помню. Кажется, Турсунов. Он позвонил мне 20 августа часов в девять утра.
""", [
        'MEETING 09-05 19:30±15 Tursunova+Xolmatov @pool',
        'DENIAL DIRECTOR_OF Delfin Servis LLC',
    ], [7, 10, 19]),
    "talk05": ("""TRANSCRIPT OF INTERVIEW
Interviewee: Bekzod Tursunov (swimming coach)
Interviewer: Dilshod Yusupov
Held on 24 September 2026 at 16:00, Swimming Pool Delfin

YUSUPOV: Where were you on the afternoon of 13 September?
TURSUNOV: Here, at the pool. I had training from three to five.
YUSUPOV: Did you go to the notary's office that day?
TURSUNOV: No. My brother might have, I didn't.
YUSUPOV: When did you last see your brother?
TURSUNOV: On the 15th, I think. I ran into him at the school at about half past four.
YUSUPOV: Do you know Jasur Xolmatov?
TURSUNOV: No.
YUSUPOV: Are you a shareholder of Delfin Servis?
TURSUNOV: Never have been.
YUSUPOV: Did you sign anything for your brother?
TURSUNOV: Yes, an acceptance act, on 3 September at the school, around noon. He asked me to.
""", [
        'DENIAL RELATED_TO Xolmatov',
        'DENIAL OWNS Delfin Servis LLC',
        'SIGNATURE 09-03 12:00±30 Tursunov @school',
    ], [7, 11]),
    "talk06": ("""Interview with Bekzod Tursunov, swimming coach
25 September 2026, 10:00

Q: Where were you at 14:00 on 14 September 2026?
A: At the school.
Q: Was anyone with you?
A: No, I was alone.
Q: And at four?
A: Still there.
Q: Where were you on 13 September between 12 and 2?
A: At the Delfin pool. I left at about three.
Q: Did you meet Jasur Xolmatov there?
A: No.
Q: Did you see your brother at the school on 15 September at 16:30?
A: Yes.
""", [
        'SIGHTING 09-14 14:00 Tursunov @school',
        'SIGHTING 09-14 16:00±15 Tursunov @school',
        'SIGHTING 09-13 13:00±60 Tursunov @pool',
        'DEPARTURE 09-13 15:00±30 Tursunov @pool',
    ], [15]),
    "talk07": ("""Опрос свидетеля
Опрашиваемый: Каримова Лола Анваровна, бухгалтер
Дата: 26.09.2026, 11:30

Вопрос: Где Вы были 10 сентября 2026 г. в 11:00?
Ответ: В школе, на совещании у директора.
Вопрос: А 13 сентября в обед?
Ответ: Дома. К нотариусу я не ездила.
Вопрос: Когда Вы пришли на работу 14 сентября?
Ответ: В восемь десять.
Вопрос: А ушли?
Ответ: Без двадцати шесть, как обычно.
Вопрос: Был ли Турсунов Баxром в школе в 15:00?
Ответ: Не могу сказать.
Вопрос: Вы имеете долю в ООО «Дельфин Сервис»?
Ответ: Нет, конечно.
""", [
        'ARRIVAL 09-14 08:10±15 Karimova @school',
        'DEPARTURE 09-14 17:40±15 Karimova @school',
        'DENIAL OWNS Delfin Servis LLC',
    ], [6, 8]),
}

DAIRY = {
    "talk01": ("""Record of interview with Sardor Ergashev, Head of Purchasing, Oltin Sut LLC
Conducted by: N. Abdullayev on 14 October 2026, 11:00 to 12:10
All times are local (UTC+05:00)

Q1. Where were you on 9 October 2026?
A1. At the plant. I came in at 9:45, went to the bank at lunch and was back at half past three.
Q2. Is Munisa Ergasheva a relative of yours?
A2. No, it is a common surname here.
Q3. Who owns Erga Trade?
A3. I have no idea. I have never had a share in it, if that is what you are asking.
Q4. When did you last meet her?
A4. We met once, on 14 September 2026 at 10:00, at the tax office.
Q5. Did you hand over any USB stick to the IT department?
A5. I gave it back in July. I don't own a flash drive.
Q6. Did anybody else use your login?
A6. I shared my password with Anvar Rasulov on 1 October, he needed the stock report.
""", [
        'ARRIVAL 10-09 09:45 Ergashev @dairy',
        'ARRIVAL 10-09 13:00±60 Ergashev @bank_branch',
        'ARRIVAL 10-09 15:30±15 Ergashev @dairy',
        'DENIAL RELATED_TO Ergasheva',
        'DENIAL OWNS Erga Trade LLC',
        'MEETING 09-14 10:00 Ergashev+Ergasheva',
        'DENIAL ISSUED_TO device:any_usb',
        'CREDENTIAL_SHARED 10-01 12:00±720 Ergashev+Rasulov',
    ], []),
    "talk02": ("""Беседа с А. Т. Расуловым, кладовщиком                                   15 октября 2026 г., 10:00
(записал Н. Абдуллаев)

1. 9 октября Расулов пришёл на завод в 8:15, как обычно, и ушёл в начале седьмого.
2. Около половины четвёртого он видел Эргашева С. А. у проходной завода, тот был с какой-то женщиной.
3. 10 октября в десять утра Расулов сдал на складе накладную за сырьё.
4. С Эргашевой Мунисой он не знаком.
5. По словам Холматовой, Эргашев 8 октября был в Тбилиси.
""", [
        'ARRIVAL 10-09 08:15 Rasulov @dairy',
        'DEPARTURE 10-09 18:10±30 Rasulov @dairy',
        'DENIAL RELATED_TO Ergasheva',
    ], [5, 6, 8]),
    "talk03": ("""TUSHUNTIRISH XATI

Men, Ergasheva Munisa, "ERGA TRADE" MChJ rahbari, quyidagilarni ma'lum qilaman.

2026-yil 14-sentabr kuni ertalab soat 10:05 da Davlat xizmatlari markaziga hujjatlarni o'zim topshirdim.
5-oktabr kuni zavodga borganim yo'q. Shartnomani 2-oktabr kuni soat to'rtlarda bank filialida imzolaganman.
Sardor Ergashev mening akam, buni yashirmayman.
Men "Oltin Sut" MChJda hech qachon ishlamaganman.

15.10.2026            (imzo) M. Ergasheva
""", [
        'SIGNATURE 10-02 16:00±30 Ergasheva',
        'ADMISSION 10-15 12:00±720 Ergashev',
    ], [5, 6]),
    "talk04": ("""STATEMENT OF DILFUZA HOLMATOVA
Fergana, 16 October 2026

I have been the accountant of Oltin Sut LLC since 2021.

On 5 October 2026 at 9:15 a.m. Mr Ergashev approved the payment to Erga Trade; I had entered it ten
minutes earlier. I was supposed to meet him at the bank at 11:00 that day, but he cancelled. If I had
known who owns the company, I would not have entered it.

The next day I met Anvar Rasulov at the plant at 8:30 and told him about it.

On Friday I saw Mr Ergashev leave the plant at six.

I never signed the contract with Erga Trade, and nobody asked me to.

My last working day before the leave was 12 October; I left the office at 18:20 and flew to Istanbul
the next morning.

I am not related to Mr Ergashev or to his sister.

Signed: D. Holmatova
""", [
        'MEETING 10-06 08:30 Holmatova+Rasulov @dairy',
        'DEPARTURE 10-12 18:20 Holmatova @dairy',
        'DENIAL RELATED_TO Ergashev',
    ], [4, 6, 7, 12]),
    "talk05": ("""WITNESS STATEMENT OF ANVAR RASULOV
Date of statement: 17 October 2026

1. I am the storekeeper of the plant and have worked there for six years.
2. On 9 October 2026 I started work at a quarter past eight. Mr Ergashev turned up at about 9:45 and
   went out again shortly after twelve.
3. At around 15:30 he came back with a woman I did not know. They stayed in his office until four.
4. Later the same day, at about 17:00, I met Dilfuza Holmatova at the gate of the plant and gave her
   the keys.
5. I confirm that I signed the handover act for the raw material on 10 October 2026 at 10:00 in the
   store of the plant, together with Dilfuza Holmatova.
6. I have never owned any part of Erga Trade LLC. I do not know its director, Munisa Ergasheva.
""", [
        'ARRIVAL 10-09 09:45±30 Ergashev',
        'MEETING 10-09 17:00±30 Holmatova+Rasulov @dairy',
        'SIGNATURE 10-10 10:00 Holmatova+Rasulov @dairy',
        'DENIAL OWNS Erga Trade LLC',
        'DENIAL RELATED_TO Ergasheva',
    ], [5, 6, 7]),
    "talk06": ("""SO'ROV BAYONNOMASI
Sana: 2026-yil 18-oktabr, 10:15
So'ralgan shaxs: Holmatova Dilfuza, bosh hisobchi

Savol: 9-oktabr kuni soat 11:00 da qayerda edingiz?
Javob: Bankda edim.
Savol: Zavodga qachon qaytdingiz?
Javob: Soat uchlarda.
Savol: "ERGA TRADE"da ulushingiz bormi?
Javob: Yo'q.
Savol: Sardor Ergashevni o'sha kuni ko'rdingizmi?
Javob: Ha, soat beshda, zavodda.
""", [
        'SIGHTING 10-09 11:00 Holmatova @bank_branch',
        'DENIAL OWNS Erga Trade LLC',
        'SIGHTING 10-09 17:00±15 Ergashev+Holmatova @dairy',
    ], [8]),
    "talk07": ("""Interview of Anvar Rasulov, storekeeper, on 18 October 2026

Q: What time do you usually come to work?
A: At eight.
Q: And on 9 October?
A: A bit later, 8:15.
Q: When did Mr Ergashev leave the plant that day?
A: He left shortly after twelve and came back at 15:30.
Q: Were you at the plant on 8 October from 9 to 17?
A: Yes, the whole day.
Q: Did you go to the bank that day?
A: I did, at 2 p.m., for half an hour.
Q: Who signed the waybill on 7 October?
A: I did.
""", [
        'ARRIVAL 10-09 08:15 Rasulov',
        'DEPARTURE 10-09 12:10±30 Ergashev @dairy',
        'ARRIVAL 10-09 15:30 Ergashev @dairy',
        'SIGHTING 10-08 13:00±240 Rasulov @dairy',
        'ARRIVAL 10-08 14:00±15 Rasulov @bank_branch',
    ], [4, 14]),
}

BRIDGE = {
    "talk01": ("""RECORD OF INTERVIEW
Person interviewed: Otabek Nazarov, project manager
Interviewing officer: Capt. R. Hakimov
Place and time: Chirchiq city prosecutor's office, 3 November 2026, 09:40

Q. Please describe your movements on 20 October 2026.
A. I was at head office until lunch. Around one I drove to Chirchiq, and I got to the site shortly
   before three. I stayed there till evening.
Q. Did anybody see you at the site?
A. Doniyor Sobirov, the foreman. We inspected the piles together.
Q. When was contract TB-17 signed, and by whom?
A. It was signed on the 6th of October, at ten in the morning, in my office. Feruza Qodirova signed
   for Temir Beton and I signed for the Trust.
Q. Had you met Ms Qodirova before?
A. No, that was the first time.
Q. Do you have any financial interest in Temir Beton?
A. None whatsoever.
Q. A laptop and a flash drive were issued to you. Where are they now?
A. The laptop is on my desk. I was never given a flash drive.
""", [
        'ARRIVAL 10-20 13:00±30 Nazarov',
        'ARRIVAL 10-20 14:50±30 Nazarov @site',
        'SIGNATURE 10-06 10:00±15 Nazarov+Qodirova @head_office TB-17',
        'DENIAL RELATED_TO Qodirova',
        'DENIAL OWNS Temir Beton LLC',
        'DENIAL ISSUED_TO device:any_usb',
    ], []),
    "talk02": ("""ОБЪЯСНЕНИЕ
г. Ташкент                                                              5 ноября 2026 года

Я, Ким Елена Владимировна, главный бухгалтер, по существу заданных мне вопросов могу пояснить
следующее:

В организации работаю с 2019 года. 20 октября 2026 года я пришла на работу в 8 часов 50 минут и
находилась в офисе до 18:30. Около 12 часов дня видела, как Назаров О. Ш. уходил с какой-то папкой.

Счёт от ООО «Темир Бетон» поступил 21 октября, оплатила я его в тот же день по указанию Назарова.

С Кодировой Ферузой я лично не знакома, видела её один раз, 6 октября, когда она приезжала в
главный офис подписывать договор.

22 октября в 14 часов я сдала отчёт в налоговую инспекцию.

К учредителям ООО «Темир Бетон» отношения не имею.

Записано с моих слов верно, мною прочитано.                         Ким Е. В.
""", [
        'ARRIVAL 10-20 08:50 Kim @head_office',
        'DENIAL RELATED_TO Qodirova',
    ], [8, 10, 15]),
    "talk03": ("""SO'ROV BAYONI
Sana: 2026-yil 4-noyabr, soat 15:20
So'ralgan: Sobirov Doniyor, prorab
So'radi: R. Hakimov

Savol: 20-oktabr kuni Nazarov maydonga keldimi?
Javob: Ha, keldi. Soat uchga yaqin edi. Besh yarimda birga chiqib ketdik.
Savol: Undan oldin uni qachon ko'rgansiz?
Javob: 17-oktabr, shanba kuni, soat 12 larda choyxonada uchrashganmiz.
Savol: Temir Beton bilan aloqangiz bormi?
Javob: Yo'q, hech qanday aloqam yo'q. Rahbarini ham tanimayman.
Savol: 6-oktabrda shartnoma imzolanganda qayerda edingiz?
Javob: Qurilish maydonida edim, ertalabdan kechgacha.
""", [
        'DEPARTURE 10-20 17:30±15 Nazarov+Sobirov',
        'MEETING 10-17 12:00±30 Nazarov+Sobirov',
        'DENIAL OWNS Temir Beton LLC',
        'DENIAL DIRECTOR_OF Temir Beton LLC',
        'SIGHTING 10-06 13:30±270 Sobirov @site',
    ], [7]),
    "talk04": ("""Statement

My name is Zilola Umarova. I am a procurement officer at the Bridge Repair Trust.

I first heard of Temir Beton on 29 September, when Mr Nazarov forwarded me their offer. On 1 October,
at 16:15, I met their director, Feruza Qodirova, at the Choyxona Navruz in Chirchiq; the foreman,
Doniyor Sobirov, was with us. We talked for an hour.

On October 5th I took the registration papers of the company to the State Registry Office and filed
them there at 11:10. I did this as a favour to Ms Qodirova.

I was not present when the contract was signed. Mr Nazarov told me that it had been signed on
6 October at the site.

On the morning of 20 October I was at the head office. I left at noon.

I am not a relative of Ms Qodirova, we studied together.

Zilola Umarova
Tashkent, 6 November 2026
""", [
        'MEETING 10-01 16:15 Qodirova+Umarova @teahouse',
        'IN_PERSON_FILING 10-05 11:10 Umarova @registry',
        'SIGHTING 10-20 09:00±180 Umarova @head_office',
        'DEPARTURE 10-20 12:00±15 Umarova @head_office',
        'DENIAL RELATED_TO Qodirova',
    ], [5, 12]),
    "talk05": ("""Опрос Кодировой Ферузы, директора ООО «Темир Бетон»
07.11.2026, 12:00, г. Чирчик

- Когда Вы подписали договор TB-17?
- Шестого октября, после обеда. Часа в четыре.
- Где?
- На стройплощадке, в вагончике. Назаров приехал туда сам.
- Вы знакомы с Умаровой?
- Нет.
- Кто является бенефициаром компании?
- Я единственный учредитель.
- Где Вы находились 20 октября с 14 до 18 часов?
- В Алматы, в гостинице Ала-Тау. Вернулась 21-го утром.
""", [
        'SIGNATURE 10-06 16:00±15 Qodirova @site TB-17',
        'DENIAL RELATED_TO Umarova',
        'SIGHTING 10-20 16:00±120 Qodirova @ala_tau',
        'ARRIVAL 10-21 09:00±180 Qodirova',
    ], []),
    "talk06": ("""Meeting note - talk with D. Sobirov (DS), 4 Nov 2026
by R. Hakimov

DS says he was at the site all day on 6 Oct, 8:00 to 19:00, and that nobody signed anything there.
He met Nazarov at the teahouse on Sat 17 Oct around noon. Umarova not present.
On 20 Oct Nazarov arrived at the site approx 15:00, left approx 17:30.
DS has never had dealings with Temir Beton, "don't know the woman".
I asked DS about the missing cement at 11:30 and left the site at noon; he could not explain it.
""", [
        'SIGHTING 10-06 13:30±330 Sobirov @site',
        'MEETING 10-17 12:00±30 Nazarov+Sobirov',
        'ARRIVAL 10-20 15:00±30 Nazarov @site',
        'DEPARTURE 10-20 17:30±30 Nazarov @site',
    ], [8]),
    "talk07": ("""Справка о беседе
03.11.2026 в 17:00 в помещении главного офиса проведена беседа с Умаровой Зилолой, специалистом по
закупкам. Беседу провёл Р. Хакимов.

Умарова пояснила, что 5 октября в 11:10 подала документы в госреестр по просьбе Кодировой. 1 октября
около 16 часов она встречалась с Кодировой и Собировым в чайхане «Навруз» в Чирчике. При подписании
договора не присутствовала. 20 октября находилась в главном офисе, ушла в полдень.
""", [
        'IN_PERSON_FILING 10-05 11:10 Umarova @registry',
        'MEETING 10-01 16:00±30 Qodirova+Sobirov+Umarova @teahouse',
        'DEPARTURE 10-20 12:00±15 Umarova @head_office',
    ], []),
    "talk08": ("""INTERVIEW - FERUZA QODIROVA, DIRECTOR, TEMIR BETON LLC
7 November 2026, 12:00 (Tashkent time)
Present: R. Hakimov

Hakimov: When did you sign contract TB-17?
Qodirova: On 6 October. It must have been about four, we'd had lunch before.
Hakimov: Mr Nazarov says it was at ten in the morning at head office.
Qodirova: He is wrong. I came to the site at 15:30 and we signed in the site cabin half an hour later.
Hakimov: Is Ms Umarova a friend of yours?
Qodirova: I wouldn't call her a friend. We were at university together.
Hakimov: And on the 20th of October?
Qodirova: I was in Almaty. I checked in at the Ala-Tau at 13:00 and flew back the following morning on
KC 127 at 8:15.
""", [
        'SIGNATURE 10-06 16:00±30 Qodirova TB-17',
        'SIGNATURE 10-06 12:00±720 Nazarov+Qodirova @site',
        'ARRIVAL 10-06 15:30 Qodirova @site',
        'ARRIVAL 10-20 13:00 Qodirova @ala_tau',
        'FLIGHT 10-21 08:15 Qodirova @kc127',
    ], []),
}
