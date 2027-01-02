# CONTRANEXIS is the new name of this project (formerly ALIBI). Package names, paths, environment
# variables and file formats keep the old name for compatibility.
"""The layout of a document, read by code: tables and records written as 'Name: value' lines (D44).

Records are printed by programs: a bank statement, a door log, a list of approvals. Their layout says what
each value is, so reading it needs no model. This module finds the layout and names the fields; it does not
decide what happened (record_reader.py does) and it never fills in a value that is not there.

- tables: columns cut by '|', ';', tabs or commas, or aligned with spaces. A row may go on over the next
  lines (an account under the name of its holder); a payment printed without a date has the date above it.
  Titles may be printed in two lines. A column whose title is an unusual one is named by what its cells hold
  (dates, people, companies, in and out), if the table has no other column of that meaning;
- records: lines 'Payee ........ X', 'Account holder : Y', 'Guest   Z', grouped between blank lines. A name
  that comes again starts a new record;
- field_of(): what a column title or a field name means, in English, Russian and Uzbek."""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from dataclasses import dataclass, field

from .source_values import _MONTH_RE, dated
from .who import legal_form, split_person, surely_person

MAX_COLUMNS = 40
RULER = re.compile(r"[\s\-+=|:_*─━═]*")


# --- what a title means ---
# canonical name -> the titles it has, as regular expressions on title_key() of the text
_FIELDS = {
    "datetime": r"timestamp|time ?stamp|date ?time|date (?:and |, )?time|ts(?: utc)?|event time|logged at|when|created(?: at)?|(?:changed|modified|updated)(?: at| on)|"
                r"(?:executed|processed|completed|settled|carried out)(?: on| at)|исполнено|проведено|(?:bajarilgan|o tkazilgan)(?: sana(?:si)?| vaqti)?|(?:session |log ?in |connection )?start(?:ed)?(?: at| time)?|log ?in time|connected(?: at)?|logged (?:in|on)(?: at)?|"
                r"дата (?:и |, )?время(?: (?:события|операции|изменения|прохода|записи))?|время события|начало(?: сеанса| сессии)?|время входа|когда|дата изменения|sana (?:va )?vaqt(?:i)?|boshlanishi|boshlangan(?: vaqti)?|o zgartirilgan(?: vaqti| sana)?",
    "ended": r"(?:session |log ?out |connection )?end(?:ed)?(?: at| time)?|log ?out time|disconnected(?: at)?|logged (?:out|off)(?: at)?|"
             r"окончание(?: сеанса| сессии)?|конец(?: сеанса)?|время выхода|tugashi|tugagan(?: vaqti)?",
    "date": r"date|day|(?:posting|value|booking|transaction|entry|operation|operating|payment|transfer|accounting|settlement|visit|event) date|date of (?:the )?(?:transaction|operation|payment|transfer|posting|visit|entry)|"
            r"дата(?: (?:операции|опер|оп|проводки|пров|события|платежа|перевода|записи|визита|посещения|проведения|валютирования|совершения(?: операции)?|сделки|прохода))?|день|число|"
            r"sana(?:si)?|kun(?:i)?|(?:operatsiya|amaliyot|to lov|o tkazma|tashrif) (?:sanasi|kuni)",
    "doc_date": r"signed on|date signed|date of signature|дата подписания|imzolangan sana(?:si)?|(?:document|doc|invoice|contract|order) date|date of (?:the )?(?:document|invoice|contract|order)|дата (?:документа|док|сч[её]та|договора|заявки|приказа)|(?:hujjat|shartnoma|buyruq) sanasi",
    "time": r"time|hour|time of day|local time|время(?: операции| прохода| визита)?|час|vaqt|vaqti|soat|soati",
    "approved_at": r"approved (?:at|on)|approval (?:time|date)|date (?:approved|of approval)|decided (?:at|on)|(?:дата|время) (?:утверждения|согласования|одобрения|решения|визирования)|"
                   r"tasdiqlangan (?:sana|vaqt)(?:i|si)?|tasdiqlash (?:sanasi|vaqti)",
    "posted_at": r"posted (?:at|on)|(?:дата|время) проведения",
    "approver": r"approved(?: by)?|approver|approving officer|authori[sz]ed by|authori[sz](?:er|ing officer)|released by|signed off by|sign off|"
                r"decided by|decision (?:by|maker)|(?:кто )?(?:утвердил|согласовал|одобрил|разрешил|санкционировал|акцептовал|решил)[аи]?|решение принял[аи]?|утверждено|утверждающий|согласующий|согласовано|одобрено|виза|завизировал[аи]?|"
                r"tasdiqladi|tasdiqlagan|tasdiqlovchi|ruxsat ber(?:di|gan)|kelishdi|ma qulladi",
    "requester": r"requested by|requestor|requester|entered by|prepared by|initiated by|initiator|submitted by|raised by|created by|drafted by|"
                 r"(?:кто )?(?:вн[её]с|подготовил|создал|запросил|составил|оформил|завёл|завел)(?:ла|а|и)?|инициатор|заявитель|автор(?: заявки)?|"
                 r"kiritdi|kiritgan|tayyorladi|tayyorlagan|so rovchi|so radi|so ragan|tuzdi|tuzgan|yaratdi|yaratgan|tashabbuskor",
    "poster": r"posted by|booked by|entry by|poster|(?:кто )?(?:пров[её]л|провела|записал[а]?)|o tkazgan|o tkazdi",
    "payee": r"(?:payee|vendor|supplier|beneficiary|creditor)(?: name)?|name of (?:the )?(?:payee|vendor|supplier|beneficiary)|paid to|pay to|to whom|recipient|"
             r"получатель(?: платежа| средств)?|поставщик|бенефициар|кому|(?:наименование|название) (?:получателя|поставщика)|oluvchi(?: nomi)?|yetkazib beruvchi(?: nomi)?|ta minotchi|kimga|benefitsiar",
    "payer": r"(?:payer|remitter|sender)(?: name)?|paid by|paid from|from whom|ordering (?:customer|party)|плательщик|отправитель(?: платежа)?|от кого|(?:наименование|название) плательщика|"
             r"to lovchi(?: nomi)?|yuboruvchi|kimdan",
    "payer_account": r"(?:payer|remitter|debit|from|sender)(?: s)? (?:account|acct|iban)(?: no| number)?|account (?:of )?(?:the )?payer|сч[её]т (?:плательщика|отправителя|дебета|списания)|дебет сч[её]та|"
                     r"(?:to lovchi|yuboruvchi)(?:ning)? hisob\w*(?: raqami)?",
    "counterparty": r"counter ?part(?:y|ies)(?: and account| name)?|counter party|other (?:party|side)|party|customer|(?:payee|payer|beneficiary|remitter|sender|recipient|ordering party|from|to) / (?:payee|payer|beneficiary|remitter|sender|recipient|ordering party|from|to)|"
                    r"покупатель|xaridor|контрагент(?: и сч[её]т)?|(?:наименование|название) контрагента|корреспондент|вторая сторона|"
                    r"(?:плательщик|получатель|отправитель|от кого|кому) / (?:плательщик|получатель|отправитель|от кого|кому)|kontragent(?: nomi)?|qarshi tomon|"
                    r"(?:kimdan|kimga|to lovchi|oluvchi|yuboruvchi) / (?:kimdan|kimga|to lovchi|oluvchi|yuboruvchi)",
    "other_account": r"(?:counter ?party|partner|beneficiary|payee|recipient|credit|to|supplier|vendor)(?: s)? (?:account|acct|iban)(?: no| number)?|account (?:of )?(?:the )?(?:payee|beneficiary|counter ?party|supplier|vendor)|"
                     r"(?:номер )?(?:сч[её]та?|р с|iban) (?:контрагента|получателя|корреспондента|поставщика|кредита|зачисления)|кредит сч[её]та|"
                     r"(?:kontragent|oluvchi|qarshi tomon|yetkazib beruvchi)(?:ning)? hisob\w*(?: raqami)?",
    "account": r"account(?: (?:no|number))?|iban|acct(?: no)?|a c(?: no)?|bank account|сч[её]т|(?:номер|№) сч[её]та|р с|расч[её]тный сч[её]т|hisob(?: raqami)?|hisobvaraq(?: raqami)?",
    "account_holder": r"(?:account )?(?:holder|owner) name|account (?:holder|owner|name)|name of account(?: holder)?|client|customer name|владелец сч[её]та|клиент(?: банка)?|наименование клиента|hisob(?:varaq)? egasi|mijoz",
    "debit": r"debits?(?: amount)?|withdrawals?|withdrawn|paid out|money out|dr|amount debited|дебет|расходы?|списани[ея]|списано|снято|(?:сумма|оборот) по дебету|сумма дебета|chiqim(?:lar)?|debet|yechilgan|yechildi",
    "credit": r"credits?(?: amount)?|deposits?|deposited|paid in|money in|cr|amount credited|кредит|приход|поступлени[ея]|поступило|зачислено|внесено|(?:сумма|оборот) по кредиту|сумма кредита|kirim(?:lar)?|kredit|tushum|tushgan|tushdi",
    "side": r"d c|dr cr|dt ct|dc|c d|debit credit|debit or credit|дт кт|д к|дебет кредит|приход расход|расход приход|kirim chiqim|chiqim kirim",
    "amount": r"(?:net |gross |total |payment |paid |transaction |transfer |invoice )?amount(?: paid| due| payable)?|amt|sum|value|"
              r"сумма(?: (?:платежа|операции|перевода|оплаты|к оплате|документа|договора|сделки|проводки|в валюте|в валюте сч[её]та))?|к оплате|summa(?:si)?|(?:to lov|o tkazma|operatsiya) summasi|miqdor(?:i)?",
    "balance": r"(?:running |closing |account |available )?balance|(?:исходящий |текущий )?остаток|сальдо|баланс|qoldiq|balans",
    "currency": r"currency(?: code)?|ccy|cur|curr|валюта(?: сч[её]та| операции| платежа)?|valyuta(?: turi)?",
    "reference": r"ref(?:erence)?(?: no| number)?|(?:seq|no|nr|id|№|n|#|number|entry|row|line|item|record|voucher|order|trace|txn|trn)(?: (?:no|id|number))?|номер|raqam|run id|je no|invoice(?: no)?|(?:doc|document|transaction) (?:no|id|number)|п п|t r|пп|"
                 r"(?:№|номер) (?:док|документа|п п|пп|заявки|записи|операции|платежа|сч[её]та фактуры)|док(?:умент)? №|(?:hujjat|ariza|yozuv|tartib) (?:raqami|№)",
    "card": r"(?:access )?card(?: no| id| number)?|badge(?: no| id| number)?|pass(?: no| number)?|(?:(?:№|номер) )?(?:карт[аы]|пропуска?)(?: №)?|karta(?: raqami)?|ruxsatnoma(?: raqami)?",
    "surname": r"surname|last name|family name|фамилия|familiya(?:si)?",
    "given": r"first name|given names?|forename|имя|ism(?:i)?",
    "patronymic": r"patronymic|middle name|отчество|otasining ismi|sharifi",
    "person": r"(?:card |badge |pass )?holder|cardholder|(?:full |staff |user |guest |visitor |employee |passenger )?name|name of (?:the )?(?:employee|visitor|guest|passenger|holder|person)|full ?name|surname and (?:name|initials)|"
              r"person|employee(?: name)?|staff(?: member)?|visitor|driver|guest(?: name)?|passenger(?: name)?|participant|who|"
              r"(?:фио|ф и о)(?: (?:сотрудника|работника|посетителя|гостя|пассажира|владельца|водителя))?|фамилия (?:и )?(?:имя отчество|имя|инициалы|и о)|держатель(?: карты| пропуска)?|кто|"
              r"сотрудник|работник|владелец (?:карты|пропуска)|посетитель|водитель|гость|пассажир|"
              r"(?:xodim(?:ning)? |mehmon(?:ning)? )?(?:f i sh|f i o|fish)|xodim|(?:ismi sharifi|ism familiya(?:si)?|familiya(?:si)? (?:va )?ismi?|ismi familiyasi)|karta egasi|tashrif buyuruvchi|tashrifchi|haydovchi|mehmon|yo lovchi|kim",
    "user": r"user(?: ?name| id| account)?|log ?in(?: name)?|logon name|account name|operator|(?:changed|modified|updated|edited|performed|done|executed) by|by|actor|subject|"
            r"пользователь|имя пользователя|(?:имя )?уч[её]тн(?:ая запись|ой записи)|уч[её]тка|логин|оператор|(?:кто )?(?:изменил|выполнил|обновил)[аи]?|автор изменения|"
            r"foydalanuvchi(?: nomi)?|o zgartirdi|o zgartirgan|bajardi|bajargan",
    "appeared": r"appeared in person|signed in person|applicant|явил(?:ся|ась|ись) лично|явивш[а-я]+ся|shaxsan kelgan|ariza beruvchi",
    "reader": r"(?:card )?reader(?: name)?|door(?: name)?|gate|turnstile|barrier|terminal|(?:access|control|entry) (?:point|zone|control point)|checkpoint|entrance|"
              r"считыватель|дверь|турникет|ворота|шлагбаум|проходная|кпп|пост(?: охраны)?|(?:точка|место|зона) (?:прохода|доступа|контроля)|контрольная точка|"
              r"eshik|turniket|darvoza|o quvchi(?: qurilma)?|o tish (?:nuqtasi|joyi)|nazorat (?:punkti|nuqtasi)|kirish nuqtasi",
    "direction": r"dir(?:ection)?|in ?/? ?out|entry exit|movement(?: type)?|направление(?: прохода)?|(?:вход|въезд|приход) ?/? ?(?:выход|выезд|уход)|событие прохода|(?:тип|вид) прохода|проход|yo nalish(?:i)?|kirish ?/? ?chiqish|kirdi chiqdi|harakat(?: turi)?",
    "action": r"action|(?:event|activity|operation|action) (?:name|type|description)|event|operation|activity|act|(?:тип |вид |описание |наименование )?(?:действи[ея]|событи[ея]|операци[яи])|нотариальное действие|"
              r"(?:amal|hodisa|voqea|operatsiya)(?: turi| nomi)?",
    "device": r"host(?: ?name)?|workstation(?: name)?|computer(?: name)?|machine|device(?: name)?|pc(?: name)?|asset|model(?: / hostname)?|model hostname|item|equipment|"
              r"(?:имя |наименование )?(?:устройств[оа]|рабоч(?:ая станция|ей станции)|компьютера?|хоста?|оборудовани[ея])|пк|арм|рабочее место|qurilma(?: nomi)?|kompyuter(?: nomi)?|jihoz(?: nomi)?",
    "device_type": r"type|device type|тип(?: устройства| оборудования)?|turi|qurilma turi",
    "serial": r"(?:manufacturer )?serial(?: (?:no|number))?|s n|sn|(?:серийный|сер|заводской|зав) (?:номер|№)|seriya(?: raqami)?",
    "tag": r"(?:asset|inventory) (?:tag|no|number|id)|инв(?:ентарный)? (?:номер|№)|inventar(?: raqami)?",
    "assigned": r"(?:assigned|issued|handed(?: over)?|given) to|assignee|custodian|received by|taken by|кому выдан[оаы]?|выдан[оаы]?(?: кому)?|(?:за кем )?закреплен[оаы]?(?: за)?|(?:кто )?(?:получил|принял)[аи]?|"
                r"ответственный|материально ответственное лицо|kimga berilgan|berilgan|qabul qil(?:di|gan)|oldi|olgan|mas ul(?: shaxs)?",
    "issued": r"(?:date )?issued(?: on)?|issue date|date of issue|handed out|date (?:assigned|given|handed over)|assigned on|дата (?:выдачи|передачи|получения|закрепления)|когда выдан[оаы]?|"
              r"(?:berilgan|topshirilgan) (?:sana|vaqt)(?:i|si)?",
    "file": r"(?:file|document|object)(?: ?name| path)?|path|объект доступа|(?:имя |путь к )?(?:файла?|документа?|файлу)|путь|fayl(?: nomi)?|hujjat(?: nomi)?",
    "label": r"label|classification|sensitivity|marking|гриф|классификация|метка|maxfiylik(?: darajasi)?",
    "title": r"title|position|job(?: title)?|post|role|function|designation|(?:занимаемая )?должность|lavozim(?:i)?|vazifasi",
    "department": r"department|dept|division|unit|section|подразделение|отдел|служба|bo lim(?:i)?|bo linma(?:si)?",
    "hired": r"hire date|hired(?: on)?|(?:employment )?start date|joined(?: on)?|employed (?:since|from)|in post since|работает с|date (?:hired|joined|of (?:hire|employment))|дата (?:при[её]ма(?: на работу)?|трудоустройства)|принят[а]?(?: на работу)?|"
             r"ishga (?:qabul qilingan|kirgan|olingan)(?: sana(?:si)?)?|ish boshlagan sanasi",
    "limit": r"(?:maximum |max )?(?:payment )?(?:approval |authori[sz]ation |signing |signature |spending )?limit(?: per payment| single payment| amount)?|"
             r"(?:payment|approval|signing|spending) (?:authority|threshold)(?: limit)?|authority limit|(?:may )?approves?(?: payments?)?(?: alone)? up to|"
             r"(?:предельный )?лимит(?: (?:на )?(?:утверждени[ея]|согласовани[ея]|подпис[иь]|одобрени[ея]))?(?: платежей| платежа)?|(?:предельная|максимальная) сумма (?:утверждения|согласования|одобрения|платежа)(?: платежей| платежа)?|"
             r"(?:право|предел) (?:утверждения|согласования|подписи|одобрения)(?: платежей| платежа)?(?: до)?|"
             r"(?:tasdiqlash |to lov |imzo )?limiti?|(?:to lov(?:lar)?(?:ni|larni)? )?(?:tasdiqlash|imzolash|ma qullash|imzo) (?:limiti?|chegarasi|haddi)",
    "kin": r"next of kin|emergency contact(?: \d)?|(?:close )?relatives?|family members?|spouse|близк(?:ий|ие) родственник(?:и)?|контактное лицо|родственники?|члены семьи|супруг(?:а)?|yaqin qarindosh(?:i|lari)?|oila a zolari",
    "relation": r"relation(?:ship)?(?: \d)?|kinship|степень родства|родство|кем приходится|qarindoshlik(?: darajasi)?|kimi bo ladi",
    "location": r"location|geo ?ip|geo(?:location)?|site|place|venue|premises|address|room|building|where|местонахождение|место(?: встречи| проведения)?|(?:место)?положение|адрес|объект|помещение|кабинет|здание|где|"
                r"joy(?:i)?|manzil(?:i)?|obyekt|xona|bino|qayerda",
    "ip": r"(?:source |client |remote )?ip(?: address)?|ip адрес|адрес ip|ip manzil(?:i)?",
    "vendor_id": r"(?:vendor|supplier) (?:id|no|code)|код поставщика|yetkazib beruvchi kodi",
    "registered_on": r"(?:date of )?(?:state )?registration(?: date)?|date of (?:the )?(?:state |initial |first |primary )*registration|дата первичной регистрации|incorporat(?:ed|ion)(?: on| date)?|date of incorporation|"
                     r"registered(?: on)?|(?:дата (?:государственной )?регистрации|зарегистрирован[оа]?)(?: юр(?:идического)? лица)?|дата внесения записи|ro yxatga olingan(?: sana(?:si)?)?|"
                     r"(?:davlat )?ro yxat(?:i)?dan o tgan(?: sana(?:si)?)?",
    "company": r"company(?: name)?|(?:full |short )?name of (?:the )?(?:company|(?:legal )?entity|organi[sz]ation|business|taxpayer)|legal name|(?:registered |business |trading )name|(?:legal )?entity(?: name)?|employer|"
               r"наименование(?: организации| юридического лица| предприятия| компании)?|(?:полное|сокращ[её]нное|фирменное) наименование|организация|предприятие|юридическое лицо|работодатель|место работы|"
               r"компания|субъект(?: предпринимательства)?|(?:to liq |korxona )?nomi|tadbirkorlik subyekti|korxona|tashkilot(?: nomi)?|kompaniya|ish joyi|ish beruvchi",
    "reg_no": r"registration (?:number|no)|reg(?:istration)? (?:number|no|№)|(?:company|identification|tax|business)(?: id(?:entification)?)? (?:number|no|code)|tax id|tin|"
              r"licen[cs]e (?:no|number)|регистрационный номер|(?:идентификационный|налоговый) (?:номер|код)|инн|бин|огрн|окпо|stir|ro yxat raqami",
    "director": r"director(?:\(s\)| s)?|directors|head(?: of (?:the )?(?:company|(?:legal )?entity|organi[sz]ation))?|chief executive(?: officer)?|managing director|general director|manager|ceo|officers?|генеральный директор|директор|руководитель|единоличный исполнительный орган|"
                r"rahbar(?:i)?|direktor(?:i)?|bosh direktor",
    "owner": r"(?:sole )?(?:founder|shareholder|participant)(?:\(s\)| s)?|founders|shareholders|(?:sole |beneficial )?owner(?:s|\(s\))?|members?|(?:единственный )?учредител[ьи]|"
             r"(?:единственный )?участник(?:и)?(?: общества)?|(?:состав )?учредителей|собственник(?:и)?|акционер(?:ы)?|владелец|владельцы|(?:единственный )?учредител[ьи](?: участник\w*)?(?: и)?(?: дол\w+.*)?|(?:yagona )?ta sischi(?:si|lar|lari)?(?: (?:va )?ulush\w*)?|muassis(?:i|lar|lari)?|egasi",
    "secretary": r"secretary|секретарь|kotib",
    "bank": r"bank|банк",
    "new_account": r"new (?:bank )?(?:account|iban|bank details|requisites)(?: no| number)?|новый (?:расч[её]тный )?сч[её]т|новые (?:банковские )?реквизиты|yangi hisob(?:varaq)?(?: raqami)?|yangi rekvizitlar",
    "old_account": r"(?:old|previous|former) (?:bank )?(?:account|iban|bank details|requisites)(?: no| number)?|(?:прежний|старый) (?:расч[её]тный )?сч[её]т|(?:прежние|старые) (?:банковские )?реквизиты|(?:eski|oldingi) hisob(?:varaq)?(?: raqami)?",
    "checkin": r"arriv(?:al|ed)(?: date| time)?|check(?:ed)?[ -]?in(?: date| time)?|date of arrival|in date|(?:дата )?(?:заезда?|прибыти[ея]|заселени[ея])|заехал[а]?|kelgan(?: vaqti| sana(?:si)?)?|joylashgan(?: sanasi)?|joylashish sanasi",
    "checkout": r"depart(?:ure|ed)(?: date| time)?|check(?:ed)?[ -]?out(?: date| time)?|date of departure|out date|(?:дата )?(?:выезда?|выбыти[ея]|отъезда?)|выехал[а]?|ketgan(?: vaqti| sana(?:si)?)?|chiqib ketgan(?: sanasi)?|ketish sanasi",
    "came": r"(?:first|time|clock(?:ed)?) in|in time|came(?: at| in)?|entered(?: at)?|приш[её]л|пришла|прибыл[аи]?|(?:дата и )?время (?:прихода|входа|въезда|прибытия)|keldi|kirdi|(?:kirish|kelish) vaqti|kirgan(?: vaqti)?",
    "went": r"(?:last|time|clock(?:ed)?) out|out time|left(?: at)?|went(?: out)?|уш[её]л|ушла|убыл[аи]?|уход|(?:дата и )?время (?:ухода|выхода|выезда|убытия)|ketdi|chiqdi|(?:chiqish|ketish) vaqti|chiqqan(?: vaqti)?",
    "flight": r"flight(?: no| number)?|рейс|(?:номер|№) рейса|reys(?: raqami)?",
    "route": r"route|routing|itinerary|sector|segment|маршрут(?: полёта| полета)?|направление (?:рейса|полёта|полета)|marshrut(?:i)?",
    "origin": r"from|origin|dep(?:arture)? (?:airport|city)|откуда|(?:город|пункт|аэропорт) (?:вылета|отправления)|qayerdan|uchish joyi",
    "destination": r"to|destination|arr(?:ival)? (?:airport|city)|куда|(?:город|пункт|аэропорт) (?:прил[её]та|прибытия|назначения)|qayerga|qo nish joyi",
    "departs": r"dep|std|etd|atd|off block|вылет|время вылета|отправление|uchish(?: vaqti)?",
    "arrives": r"arr|sta|eta|ata|on block|прил[её]т|время прил[её]та|qo nish(?: vaqti)?",
    "old": r"(?:old|previous|former|from) value|old|was|before|(?:старое|прежнее|предыдущее) значение|было|eski(?: qiymat(?:i)?)?|oldingi(?: qiymat(?:i)?)?",
    "new": r"(?:new|current|to) value|new|now|after|(?:новое|текущее) значение|стало|yangi(?: qiymat(?:i)?)?",
    "changed": r"(?:changed )?(?:field|attribute)(?: name| changed)?|(?:изменённое |измененное )?поле|реквизит|параметр|maydon(?: nomi)?",
    "period": r"period|range|период|davr",
    "zone": r"time ?zone|log time zone|clock|times(?: shown)?|tz|часовой пояс|vaqt mintaqasi",
    "declarant": r"declarant|declared by|заявитель декларации|декларант|deklarant",
    "organisation": r"organi[sz]ation|company or organi[sz]ation|interest in|организация интереса",
    "attendees": r"(?:required |optional )?attendees|participants|present|invitees|in attendance|attended by|присутствовали|присутствующие|участники(?: встречи| совещания| заседания)|приглаш[её]нные|qatnash(?:chilar|ganlar|di(?:lar)?)|ishtirokchilar",
    "organizer": r"organi[sz]er|meeting organi[sz]er|calendar owner|организатор|tashkilotchi",
    "topic": r"subject|topic|agenda|summary|тема|повестка(?: дня)?|mavzu(?:si)?",
    "text": r"details|(?:payment |transaction )?(?:description|details|purpose)|purpose(?: of payment)?|text|remarks?|comments?|notes?|narrative|memo|назначение(?: платежа)?|содержание(?: операции)?|описание|примечани[ея]|основание|"
            r"комментарий|(?:to lov )?maqsad(?:i)?|izoh|tavsif|asos",
    "returned": r"returned(?: on)?|return(?: date)?|date returned|возврат|возвращ[её]н[оа]?|дата возврата|qaytarilgan(?: sana)?|qaytarish sanasi",
    "status": r"status|state|outcome|result|decision|состояние|статус|результат|решение|holat(?:i)?|natija|qaror",
}
_FIELDS = {k: re.compile(v) for k, v in _FIELDS.items()}
# titles that mean something only next to each other: money in / money out of a statement
_IN_PAIRS = ({"in": "credit", "out": "debit"}, {"receipts": "credit", "payments": "debit"}, {"received": "credit", "paid": "debit"}, {"incoming": "credit", "outgoing": "debit"},
             {"receipt": "credit", "payment": "debit"}, {"поступило": "credit", "оплачено": "debit"})


def title_key(s: str) -> str:
    """A title without case, punctuation and units: 'Approval limit, single payment (USD)' -> 'approval limit
    single payment usd'."""
    s = s.casefold().replace("ʻ", " ").replace("‘", " ").replace("’", " ").replace("'", " ").replace("`", " ")
    return re.sub(r"[^\w№/]+|_", " ", s).strip()


# a currency, a unit or a remark after the title: 'amount usd', 'posted at (UZT)', 'Сумма, USD', 'Time (UTC+05:00)', 'Сумма с НДС'
_UNIT = re.compile(r"\s+(?:(?:in |в |на )?(?:usd|eur|gbp|uzs|kzt|kgs|tjs|azn|byn|uah|aed|try|rub|chf|сум|сумах|сом|сомах|руб(?:лях)?|тенге|долл(?:арах)?|so m|som|валюте)|(?:utc|gmt)(?: \d{1,2}(?: \d{2})?)?|uzt|gst|msk|мск|"
                   r"local(?: time)?|местное(?: время)?|mahalliy(?: vaqt)?|(?:incl|excl|including|excluding|with|without|с|без|в т ч)(?: of)? (?:vat|ндс|qqs|tax))$")


def field_of(title: str) -> str | None:
    """The canonical name of a column title or a field name, None if it is not a known one."""
    key = title_key(title)
    if not key or len(key) > 60:
        return None
    for k in dict.fromkeys((key, re.sub(r"\s*/\s*", " / ", key), " ".join(key.replace("/", " ").split()))):
        for name, pat in _FIELDS.items():
            if pat.fullmatch(k):
                return name
    short = _UNIT.sub("", key)
    if short != key:
        return field_of(short)
    # 'Учредители (участники)', 'Limit (per payment)': the word before the bracket, unless the bracket says something else
    bare, inner = re.sub(r"\s*\([^()]*\)\s*", " ", title).strip(), " ".join(re.findall(r"\(([^()]*)\)", title))
    if inner and bare and title_key(bare) != key and (name := field_of(bare)) and field_of(inner) in (None, name):
        return name
    return None


# --- tables ---
@dataclass
class Row:
    line: int                                   # from 1
    cells: list[str]
    more: list[tuple[int, int, str]] = field(default_factory=list)     # (line, column, text) on the lines below

    def lines(self) -> list[int]:
        return [self.line] + [n for n, _, _ in self.more]


@dataclass
class Table:
    kind: str                                   # 'pipe', 'delimited', 'aligned'
    head: int                                   # line of the titles, 0 if there are none
    titles: list[str]
    rows: list[Row]
    fields: list[str | None] = field(default_factory=list)

    def __post_init__(self):
        if not self.fields:
            self.fields = name_columns(self.titles)
        # 'In' and 'Out' are money or the clock: the cells say which
        for was, now in (("credit", "came"), ("debit", "went")):
            i = self.column(was)
            if i is not None and now not in self.fields and title_key(self.titles[i]) in ("in", "out", "приход", "расход"):
                cells = [c for r in self.rows if re.search(r"\d", c := self.cell(r, i))]
                if cells and all(re.search(r"(?<![\d:])\d{1,2}:\d{2}(?!\d)", c) for c in cells):
                    self.fields[i] = now
        # 'Account' of a log is a login, not an account number
        i = self.column("account")
        if i is not None and "user" not in self.fields:
            cells = [c for r in self.rows if re.search(r"\w", c := self.cell(r, i))]
            if cells and sum(bool(_LOGIN_CELL.fullmatch(c)) for c in cells) * 3 >= 2 * len(cells):
                self.fields[i] = "user"
        if {"surname", "given"} <= set(self.fields) and "person" not in self.fields:     # 'Фамилия | Имя | Отчество'
            parts = [self.column(n) for n in ("surname", "given", "patronymic")]
            for r in self.rows:
                r.cells += [""] * (len(self.titles) - len(r.cells))
                r.cells.append(" ".join(v for i in parts if i is not None and (v := self.cell(r, i))))
            self.titles, self.fields = [*self.titles, "name"], [*self.fields, "person"]
        if self.head:
            self._name_by_cells()

    def _name_by_cells(self) -> None:
        """Columns with unknown titles, by what at least two thirds of their cells hold. Two columns are never given
        one meaning, and no person is named next to an amount: whether it is the approver, the cashier or the
        buyer, only the title can say."""
        for a, b in zip(range(len(self.fields)), range(1, len(self.fields))):        # 'From | Until' over two times: a stretch
            if b < len(self.titles) and (title_key(self.titles[a]), title_key(self.titles[b])) in _STRETCH and "datetime" not in self.fields \
                    and all(sum(holds(self.cell(r, i)) == "datetime" for r in self.rows) * 3 >= 2 * len(self.rows) for i in (a, b)):
                self.fields[a], self.fields[b] = "datetime", "ended"
        for i, name in enumerate(self.fields):
            title = title_key(self.titles[i]) if i < len(self.titles) else ""
            if name is not None or _NOT_ITS_DAY.search(title):
                continue
            cells = [c for r in self.rows if re.search(r"\w", c := self.cell(r, i))]
            kind, n = Counter(holds(c) for c in cells).most_common(1)[0] if cells else (None, 0)
            if kind and n * 3 >= 2 * len(cells) and not _TAKEN[kind] & {re.sub(r"_\d$", "", x) for x in self.fields if x}:
                self.fields[i] = kind

    def column(self, *names: str) -> int | None:
        """The first column with one of these meanings, in the order of the names."""
        return next((self.fields.index(n) for n in names if n in self.fields), None)

    def value(self, row: Row, *names: str) -> str:
        """The cell of that column with its continuation lines."""
        i = self.column(*names)
        return self.cell(row, i) if i is not None else ""

    @staticmethod
    def cell(row: Row, i: int) -> str:
        parts = [row.cells[i] if i < len(row.cells) else ""] + [t for _, c, t in row.more if c == i]
        return " ".join(p for p in parts if p).strip()


def name_columns(titles: list[str]) -> list[str | None]:
    """The meaning of each column. Of two columns with one meaning the first keeps it, the second gets a
    number ('kin', 'kin_2'), so a value is never read from the wrong one unnoticed."""
    keys = [title_key(t) for t in titles]
    paired = {k: v for pair in _IN_PAIRS if set(pair) <= set(keys) for k, v in pair.items()}
    names = [paired.get(k) or field_of(t) for k, t in zip(keys, titles)]
    if {"origin", "destination"} <= set(names) and set(names) & {"amount", "debit", "credit"}:     # 'From | To | Amount'
        names = [{"origin": "payer", "destination": "payee"}.get(n, n) for n in names]
    out, seen = [], {}
    for name in names:
        if name:
            seen[name] = seen.get(name, 0) + 1
            name = name if seen[name] == 1 else f"{name}_{seen[name]}"
        out.append(name)
    return out


# what a cell holds, and the meanings that leave no room for it in the same table
_LOGIN_CELL = re.compile(r"(?:[A-Za-z][\w-]*\\)?[a-z][a-z0-9]*[._-][a-z0-9]+(?:@[\w.-]+)?")
_PEOPLE = {"person", "user", "declarant", "appeared", "approver", "requester", "poster", "assigned", "surname", "given", "director", "owner", "kin", "organizer", "attendees"}
_COMPANIES = {"company", "organisation", "payee", "payer", "counterparty"}
_SUMS = {"amount", "debit", "credit", "balance"}
_TAKEN = {"datetime": {"datetime", "date"}, "date": {"datetime", "date"}, "time": {"datetime", "time", "came", "went", "departs", "arrives"}, "user": {"user", "person"},
          "person": _PEOPLE | _COMPANIES | _SUMS, "company": _COMPANIES, "direction": {"direction"}}
_STRETCH = {(a, b) for a, b in [("from", "to"), ("from", "until"), ("from", "till"), ("since", "until"), ("с", "по"), ("с", "до"), ("от", "до"), ("dan", "gacha")]}
# a day or a time in such a column is not when the thing of the row happened
_NOT_ITS_DAY = re.compile(r"(?<!\w)(?:birth|born|dob|expir\w*|valid\w*|until|till|due|planned|deadline|next|duration|hours|total|рожд\w*|срок\w*|действ\w*|до|план\w*|след\w*|"
                          r"длительн\w*|часов|итого|tug\w*|muddat\w*|amal|davomiylig\w*)(?!\w)")
IN = re.compile(r"(?<![\w-])(?:in|entry|entrance|enter(?:ed|s)?|came in|arriv(?:ed|al)|вход\w*|вош[её]л|вошла|въезд\w*|въехал\w*|приход|приш[её]л|пришла|kirish\w*|kirdi|keldi)(?![\w-])", re.I)
OUT = re.compile(r"(?<![\w-])(?:out|exit(?:ed|s)?|left|leave|leaving|depart(?:ed|ure)|выход\w*|выш[её]л|вышла|выезд\w*|выехал\w*|уход|уш[её]л|ушла|chiqish\w*|chiqdi|ketdi)(?![\w-])", re.I)


def movement(text: str) -> str | None:
    """'in', 'out', or None if the text says neither or both."""
    i, o = bool(IN.search(text)), bool(OUT.search(text))
    return "in" if i and not o else "out" if o and not i else None


def holds(cell: str) -> str | None:
    """What a cell is by itself: 'datetime', 'date', 'time', 'user', 'company', 'person', 'direction' or None."""
    days = [d for d in dated(cell) if d[2] and d[3]]
    if days:
        rest = "".join(c for i, c in enumerate(cell) if not any(a <= i < b for a, b, *_ in days))
        clock = re.search(r"(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?\s?(?:[ap]\.?m\.?)?", rest, re.I)
        rest = re.sub(rf"(?<!\w)(?:{_WEEKDAY}|T|Z|UTC|GMT)(?!\w)|[+-]\d\d:?\d\d", "", rest.replace(clock.group(0), "") if clock else rest, flags=re.I)
        return None if re.search(r"[^\W_]", rest) else "datetime" if clock else "date"
    if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", cell.strip()):
        return "time"
    if _LOGIN_CELL.fullmatch(cell):
        return "user"
    if legal_form(cell):
        return "company"
    if surely_person(split_person(cell)[0]):
        return "person"
    return "direction" if len(cell.split()) <= 2 and movement(cell) else None


def _tokens(line: str) -> list[tuple[int, int, str]]:
    """Texts of a line separated by two or more spaces (or a tab): (start, end, text)."""
    line = line.expandtabs(8)
    return [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"\S+(?: \S+)*", line)]


def _assign(tokens: list[tuple[int, int, str]], cols: list[tuple[int, int]]) -> list[int]:
    """A column for each token, left to right, each column once, with the least distance: amounts are
    right-aligned under their title, names are left-aligned, and a long name can run under the next title."""
    n, m = len(tokens), len(cols)
    far = float("inf")

    def cost(t, c):
        gap = max(0, max(t[0], c[0]) - min(t[1], c[1]))
        return (gap * 10 + 5 if gap else 0) + min(abs(t[0] - c[0]), abs(t[1] - c[1])) / 10

    best = [[far] * (m + 1) for _ in range(n + 1)]
    take = [[False] * (m + 1) for _ in range(n + 1)]
    best[0] = [0.0] * (m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            skip, use = best[i][j - 1], best[i - 1][j - 1] + cost(tokens[i - 1], cols[j - 1])
            best[i][j], take[i][j] = (use, True) if use < skip else (skip, False)
    out, i, j = [0] * n, n, m
    while i and j:
        if take[i][j]:
            out[i - 1], i = j - 1, i - 1
        j -= 1
    return out


_WEEKDAY = (r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?|понедельник|вторник|среда|четверг|пятница|суббота|воскресенье|пн|вт|ср|чт|пт|сб|вс|"
            r"dushanba|seshanba|chorshanba|payshanba|juma|shanba|yakshanba|du|se|chor|pay|ju|sha|yak")
_STAMP = re.compile(rf"^\W{{0,2}}(?:(?:{_WEEKDAY})\.?,?\s+)?" + r"(?:\d{1,4}[./-]\d{1,2}(?:[./-]\d{1,4})?|\d{1,2}[- ]?[^\W\d_]{3,9}\.?[- ]?\d{2,4}|\d{1,2}:\d{2}|"
                    + rf"\d{{1,2}}[- ](?:{_MONTH_RE})\.?(?![^\W_]))", re.I)


def _looks_like_titles(cells: list[str], known: int) -> bool:
    """Titles: short texts without dates and amounts, at least `known` of them with a known meaning."""
    filled = [c for c in cells if c.strip()]
    if len(filled) < 2 or len(filled) > MAX_COLUMNS or any(len(c) > 60 for c in filled):
        return False
    if any(_STAMP.match(c) or re.search(r"\d{3}", c) for c in filled):
        return False
    fields = [f for f in name_columns(filled) if f]
    return len(set(fields)) >= known


def _known(titles: list[str]) -> int:
    return len({f for f in name_columns(titles) if f})


def _two_lines(upper: list[tuple[int, int, str]], lower: list[tuple[int, int, str]]) -> list[tuple[int, int, str]] | None:
    """Titles printed one under the other, as one: 'Posting | Account' over 'date | number'. None if these two lines
    are not one row of titles: together they must mean more than either alone."""
    if not lower or any(_STAMP.match(t) or re.search(r"\d{3}", t) or len(t) > 40 for _, _, t in upper + lower):
        return None
    out: list[tuple[int, int, str]] = []
    for s, e, t in sorted(upper + [(s, e, "\n" + t) for s, e, t in lower], key=lambda x: (x[0], x[2].startswith("\n"))):
        if out and s < out[-1][1]:
            a, b, was = out[-1]
            if ("\n" in was) == ("\n" in t) or "\n" in was and not was.startswith("\n"):
                return None                     # two titles of one line over one of the other: a heading over a group
            out[-1] = (a, max(b, e), was + t if "\n" in t else t + was)
        else:
            out.append((s, e, t))
    joined = [(s, e, " ".join(t.split())) for s, e, t in out]
    best = max(_known([t for _, _, t in upper]), _known([t for _, _, t in lower]))
    return joined if _known([t for _, _, t in joined]) > best else None


def _aligned_table(lines: list[str], i: int) -> tuple[Table, int] | None:
    heads, top = _tokens(lines[i]), i
    if i + 1 < len(lines) and (both := _two_lines(heads, _tokens(lines[i + 1]))):
        heads, top = both, i + 1
    titles = [t for _, _, t in heads]
    sure = _looks_like_titles(titles, 2)
    if not sure and not (len(titles) > 2 and _looks_like_titles(titles, 1)):
        return None
    cols = [(s, e) for s, e, _ in heads]
    fields = name_columns(titles)
    spans: list[list[tuple[int, int] | None]] = []      # where the cells of each row stand
    stamped = next((k for k, f in enumerate(fields) if f in ("date", "datetime", "time")), None)
    money = [k for k, f in enumerate(fields) if f in ("amount", "debit", "credit")]
    rows: list[Row] = []
    j, last = top + 1, top
    while j < len(lines):
        raw = lines[j]
        if not raw.strip():
            # one blank line may separate the titles from the rows or groups of rows; text after it ends the table
            k = j + 1
            if k < len(lines) and len(_tokens(lines[k])) >= max(2, len(cols) // 2) and _fits(lines[k], cols, stamped):
                j = k
                continue
            break
        if RULER.fullmatch(raw):
            if rows:
                break
            j += 1
            continue
        tokens = _tokens(raw)
        if rows and tokens[0][0] > cols[0][1] + 1 and not _fits(raw, cols, stamped):
            # indented under the row above: a continuation of its cells
            where = _nearest(tokens, cols)
            if where is None:
                break
            placed = [""] * len(cols)
            for c, (_, _, t) in zip(_assign(tokens[:len(cols)], cols), tokens):
                placed[c] = t
            if stamped is not None and not placed[stamped] and len(tokens) > 1 and any(_MONEY.fullmatch(placed[k]) for k in money) \
                    and any(_MONEY.fullmatch(rows[-1].cells[k]) for k in money):
                # the next payment of the same day: a printout does not repeat the date
                placed[stamped] = rows[-1].cells[stamped]
                rows.append(Row(j + 1, placed))
                spans.append([None] * len(cols))
            else:
                rows[-1].more += [(j + 1, c, t) for c, (_, _, t) in zip(where, tokens)]
        elif _fits(raw, cols, stamped):
            cells = [""] * len(cols)
            if len(tokens) > len(cols):
                extra = tokens[len(cols) - 1:]
                tokens = tokens[:len(cols) - 1] + [(extra[0][0], extra[-1][1], " ".join(t for _, _, t in extra))]
            at: list[tuple[int, int] | None] = [None] * len(cols)
            for c, (s, e, t) in zip(_assign(tokens, cols), tokens):
                cells[c], at[c] = t, (s, e)
            rows.append(Row(j + 1, cells))
            spans.append(at)
        else:
            break
        last = j
        j += 1
    _part_cells(lines, cols, rows, spans)
    table = Table("aligned", i + 1, titles, rows, fields) if rows else None
    return (table, last) if table and (sure or _its_cells_say(table)) else None


def _its_cells_say(t: Table) -> bool:
    """Is this a table although only one of its titles is known? Yes, if the cells of another column are dates or
    times, in at least two rows."""
    return len(t.rows) > 1 and len({f for f in t.fields if f}) > 1 and t.column("date", "datetime", "time") is not None


def _part_cells(lines: list[str], cols: list[tuple[int, int]], rows: list[Row], spans: list) -> None:
    """A text as long as its column leaves one space before the next cell, so the two look like one. They are parted
    where the cells of that next column begin in the other rows."""
    for k in range(1, len(cols)):
        begins = [at[k][0] for at in spans if at[k]]
        start = max(set(begins), key=begins.count) if begins else 0
        if len(begins) < 2 or begins.count(start) * 3 < 2 * len(begins):
            continue
        for row, at in zip(rows, spans):
            line = lines[row.line - 1].expandtabs(8)
            before = next((c for c in range(k - 1, -1, -1) if at[c]), None)
            if at[k] is None and before is not None and at[before][0] < start < at[before][1] and line[start - 1] == " " != line[start]:
                s, e = at[before]
                row.cells[before], row.cells[k] = line[s:start].strip(), line[start:e].strip()
                at[before], at[k] = (s, start), (start, e)


_MONEY = re.compile(r"[-+–(]?\s*(?:[A-Z]{3}\s*)?\d{1,3}(?:[ ,.'\u00a0\u202f]?\d{3})*(?:[.,]\d{1,2})?\s*(?:[A-Z]{2,3})?\)?")


def _nearest(tokens, cols) -> list[int] | None:
    """Columns of a continuation line: each text under the title it starts at or overlaps most."""
    out = []
    for s, e, _ in tokens:
        under = [k for k, (cs, ce) in enumerate(cols) if s < ce and e > cs]
        k = min(under or range(len(cols)), key=lambda c: abs(cols[c][0] - s))
        if not under and abs(cols[k][0] - s) > 12:
            return None
        out.append(k)
    return out


def _fits(raw: str, cols, stamped: int | None) -> bool:
    """Is this line a row of the table? With a date or time column, the cell there must be one."""
    tokens = _tokens(raw)
    if not tokens or tokens[0][0] > cols[0][1] + 1:
        return False
    if stamped is None:
        return len(tokens) >= max(2, (len(cols) + 1) // 2)
    if len(tokens) < 2:
        return False
    where = _assign(tokens[:len(cols)], cols)
    at = next((t for c, (_, _, t) in zip(where, tokens) if c == stamped), "")
    return bool(_STAMP.match(at))


def _split(line: str, delimiter: str) -> list[str] | None:
    if delimiter == "|":
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.strip().startswith("|") else [c.strip() for c in line.split("|")]
        return cells
    try:
        return [c.strip() for c in next(csv.reader([line], delimiter=delimiter, strict=True))]
    except (csv.Error, StopIteration):
        return None


def _delimited_table(lines: list[str], i: int) -> tuple[Table, int] | None:
    for delimiter, least in (("|", 2), (";", 2), ("\t", 2), (",", 3)):
        if lines[i].count(delimiter) < least - 1:
            continue
        start = re.sub(r"^\s*#+\s*(?:fields?|columns?|поля|столбцы)\s*:\s*", "", lines[i], flags=re.I)
        cells = _split(start, delimiter)
        if not cells or len(cells) < least or len(cells) > MAX_COLUMNS:
            continue
        titled = sure = _looks_like_titles(cells, 2) and not (delimiter == "," and len([f for f in name_columns(cells) if f]) < 3)
        if not titled and len([c for c in cells if c]) > 2 and _looks_like_titles(cells, 1) and i + 1 < len(lines) and any(_STAMP.match(c) for c in _split(lines[i + 1], delimiter) or ()):
            titled = True
        if not titled and delimiter != "|":
            continue
        below = _split(lines[i + 1], delimiter) if i + 1 < len(lines) and not RULER.fullmatch(lines[i + 1]) else None
        if titled and below and len(below) == len(cells) and not any(re.search(r"\d", c) for c in below) \
                and _known([f"{a} {b}".strip() for a, b in zip(cells, below)]) > max(_known(cells), _known(below)):
            cells, i = [f"{a} {b}".strip() for a, b in zip(cells, below)], i + 1
        rows, j, last = [], i + 1 if titled else i, i
        while j < len(lines):
            raw = lines[j]
            if not raw.strip():
                if rows or not titled:
                    break
                j += 1
                continue
            if RULER.fullmatch(raw) and not raw.strip(" |"):
                break
            if RULER.fullmatch(raw):
                j += 1
                continue
            got = _split(raw, delimiter)
            if got is None or raw.count(delimiter) < least - 1 or (titled and len(got) != len(cells)) \
                    or (not titled and len(got) != len(cells)):
                break
            rows.append(Row(j + 1, got))
            last = j
            j += 1
        if titled and rows:
            table = Table("pipe" if delimiter == "|" else "delimited", i + 1, cells, rows)
            if sure or _its_cells_say(table):
                return table, last
            continue
        if not titled and len(rows) >= 2 and sum(bool(_STAMP.match(r.cells[0])) for r in rows) == len(rows):
            return Table("pipe", 0, [""] * len(cells), rows, [None] * len(cells)), last
    return None


def name_by_content(t: Table, kinds: dict[str, "callable"]) -> Table:
    """An untitled table with its columns named by what their cells hold: `kinds`: name -> test of a cell."""
    fields: list[str | None] = []
    for i in range(len(t.titles)):
        cells = [c for r in t.rows if (c := t.cell(r, i)) and not re.fullmatch(r"[-–—.\s]*", c)]
        name = next((k for k, test in kinds.items() if k not in fields and cells and sum(bool(test(c)) for c in cells) * 3 >= 2 * len(cells)), None)
        fields.append(name)
    return Table(t.kind, t.head, t.titles, t.rows, fields)


def _json_table(lines: list[str]) -> Table | None:
    """Records exported as JSON, one object on a line: a table whose titles are the names of the values."""
    rows, keys = [], []
    for n, ln in enumerate(lines, 1):
        s = ln.strip().rstrip(",")
        if not (s.startswith("{") and s.endswith("}")):
            continue
        try:
            got = json.loads(s)
        except (ValueError, RecursionError):
            continue
        flat = {}
        for k, v in got.items():
            for k2, v2 in v.items() if isinstance(v, dict) else [("", v)]:
                if not isinstance(v2, (dict, list)) and v2 is not None:
                    flat[f"{k} {k2}".strip()] = str(v2)
        keys += [k for k in flat if k not in keys]
        rows.append((n, flat))
    if len(rows) < 2 or not 2 <= len(keys) <= MAX_COLUMNS:
        return None
    titles = [re.sub(r"(?<=[a-z])(?=[A-Z])", " ", k) for k in keys]          # 'cardHolder'
    return Table("json", rows[0][0], titles, [Row(n, [flat.get(k, "") for k in keys]) for n, flat in rows])


def tables(lines: list[str]) -> list[Table]:
    """Every table of the document, in order. A line belongs to one table at most."""
    if any(ln.lstrip().startswith("{") for ln in lines[:50]) and (t := _json_table(lines)):
        return [t]
    out, i = [], 0
    while i < len(lines):
        found = None
        if lines[i].strip() and not RULER.fullmatch(lines[i]):
            found = _delimited_table(lines, i) or _aligned_table(lines, i)
        if found:
            out.append(found[0])
            i = found[1] + 1
        else:
            i += 1
    return out


# --- records of 'Name: value' lines ---
@dataclass
class Pair:
    line: int                                   # from 1
    key: str
    value: str
    field: str | None
    last: int = 0                               # the last line of the value, if it goes on
    more: list[tuple[int, str]] = field(default_factory=list)          # (line, text) of the lines it goes on over


@dataclass
class Record:
    first: int                                  # lines from 1, both included; the title belongs to the record
    last: int
    title: str
    pairs: list[Pair]

    def get(self, *names: str) -> Pair | None:
        return next((p for n in names for p in self.pairs if p.field == n), None)

    def all(self, *names: str) -> list[Pair]:
        return [p for p in self.pairs if p.field in names]


_KEY = r"[^\W\d_](?:[^:|=.;()]|(?<=\w)\.(?=\s+[\w.])){0,44}?\.?"      # 'Licence No.', 'Reg. number'
# between name and value: dots, ' . ', '=' or a colon that is not part of a time, an offset or a path
_PAIR = re.compile(rf"^\s*({_KEY}(?:\([^)]*\))?)\s*(?:\.{{2,}}\s*:?|\s\.\s|(?<!\d):(?![\\/])|(?<=\d):(?=\s)|=(?!=))\s*(\S.*)$")
# names that a date or a time may follow with nothing between: 'Arrived 21.05.2026 15:12'
_ITS_ACCOUNT = re.compile(r"(?:[A-Z]{2}\d{2}[ ]?)?[A-Z0-9]*\d(?:[ -]?[A-Z0-9]{2,}){2,}")
# 'Director - Karimova Zulfiya', 'Учредитель – ООО ...': a dash stands for the colon after the names of these fields
_DASHED = re.compile(rf"^\s*({_KEY})\s+[-–—]\s+(\S.*)$")
_WHO = {"director", "owner", "company", "payer", "payee", "approver", "requester", "assigned", "declarant", "secretary"}
_WHEN = {"date", "datetime", "time", "checkin", "checkout", "came", "went", "departs", "arrives", "issued", "returned", "registered_on", "hired", "approved_at", "posted_at", "doc_date", "ended"}
# 'EB: question' is a dialogue, not a field: one or two capitals, or the words for question and answer
_SPEAKER = re.compile(r"^(?:[A-ZА-ЯЁ]{1,2}|q|a|question|answer|в|о|вопрос|ответ|savol|javob|s|j)$", re.I)


def pairs_in(line: str, n: int) -> list[Pair]:
    """The fields a line states: 'Account : X   Currency: USD' has two, 'Client     X' one (known names only
    when nothing but spaces stands between the name and the value)."""
    if "|" in line:                                     # '| 3 | Дата регистрации | 20.05.2026 |' of an extract
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        cells = cells[1:] if len(cells) == 3 and re.fullmatch(r"[\d.)]{0,5}", cells[0]) else cells
        named = len(cells) == 2 and all(cells) and len(cells[0]) <= 60 and re.search(r"[^\W\d_]{2}", cells[0]) and not field_of(cells[1])
        return [Pair(n, cells[0], cells[1], field_of(cells[0]), n)] if named else []
    if re.match(r"^\s*[#*]{0,3}\s*\d{1,4}[./:-]\d", line):
        return []
    line = re.sub(r"^(\s*)\d{1,2}[.)]\s+(?=[^\W\d_])", r"\1", line)       # '4. Sole founder: ...' of a numbered extract
    tokens = [t for _, _, t in _tokens(line)]
    out, i = [], 0
    while i < len(tokens):
        m = _PAIR.match(tokens[i])
        if m is None and i + 1 < len(tokens):
            m = _PAIR.match(tokens[i] + " " + tokens[i + 1]) if re.match(r"^(?:\.{2,}|[:=.])(?:\s|$)", tokens[i + 1]) \
                or re.search(r"(?:\.{2,}|[:=])$", tokens[i]) else None
            if m:
                i += 1
        if m:
            key, value = m.group(1).strip(), m.group(2).strip()
            if not _SPEAKER.match(key) and len(key.split()) <= 6:
                out.append(Pair(n, key, value, field_of(key), n))
        elif (d := _DASHED.match(tokens[i])) and field_of(d.group(1).strip()) in _WHO and not field_of(d.group(2)):
            out.append(Pair(n, d.group(1).strip(), d.group(2).strip(), field_of(d.group(1).strip()), n))
        elif field_of(tokens[i]) and i + 1 < len(tokens) and not field_of(tokens[i + 1]):
            out.append(Pair(n, tokens[i], tokens[i + 1], field_of(tokens[i]), n))
            i += 1
        elif at := next((k for k in (1, 2, 3) if (rest := " ".join(tokens[i].split(" ")[k:])) and (_STAMP.match(rest) or _ITS_ACCOUNT.fullmatch(rest) and sum(map(str.isdigit, rest)) >= 12)
                         and field_of(" ".join(tokens[i].split(" ")[:k])) in (_WHEN if _STAMP.match(rest) else {"account"})), 0):
            words = tokens[i].split(" ")
            out.append(Pair(n, " ".join(words[:at]), " ".join(words[at:]), field_of(" ".join(words[:at])), n))
        elif out:
            out[-1].value += "  " + tokens[i]
        i += 1
    for p in out:
        if re.fullmatch(r"[:=.\s]*", p.value):          # 'Approved by  :' is an empty field
            p.value = ""
    return out


def records(lines: list[str], skip: set[int] = frozenset()) -> list[Record]:
    """Groups of 'Name: value' lines. `skip`: lines (from 1) that belong to a table."""
    out: list[Record] = []
    cur: Record | None = None
    title = (0, "")
    indent = 0

    def close():
        nonlocal cur
        if cur and len(cur.pairs) >= 2:
            name = [p for f in ("surname", "given", "patronymic") if (p := cur.get(f)) and p.value]
            if len(name) >= 2 and cur.get("person") is None:            # 'Фамилия: ...', 'Имя: ...' on lines of their own
                cur.pairs.append(Pair(name[0].line, "name", " ".join(p.value for p in name), "person", name[-1].line))
            out.append(cur)
        cur = None

    for n, raw in enumerate(lines, 1):
        if not raw.strip() or n in skip or RULER.fullmatch(raw):
            close()
            title = (0, "")
            continue
        found = pairs_in(raw, n)
        if found:
            keys = {title_key(p.key) for p in cur.pairs} if cur else set()
            if cur and any(title_key(p.key) in keys and p.field not in ("owner", "director") for p in found):
                close()
            if cur is None:
                cur = Record(title[0] or n, n, title[1], [])
            cur.pairs += found
            cur.last, title = n, (0, "")
            indent = len(raw) - len(raw.lstrip())
        elif cur and len(raw) - len(raw.lstrip()) > indent + 3:
            last = cur.pairs[-1]                    # an indented line under a field continues its value
            last.value, last.last, cur.last = last.value + " " + raw.strip(), n, n
            last.more.append((n, raw.strip()))
        elif cur:
            close()                                 # a line of text: the title of the next record, or prose
            title = (n, raw.strip())
        else:
            title = (n, raw.strip())
    close()
    return out


_TOTAL = re.compile(r"(?:grand |order |invoice )?total(?: (?:amount|value|price|sum|due|to pay))?|(?:order |purchase |contract )?(?:value|price)|итого(?: к оплате)?|всего(?: к оплате)?|цена|стоимость|jami|narxi")


class DocLayout:
    """The layout of one document, found on first use."""

    def __init__(self, lines: list[str]):
        self.lines, self._tables, self._records, self._rows, self._at, self._pairs = lines, None, None, None, None, None
        self.own_accounts: dict[int, tuple[str, str]] = {}      # of each table, by its first row (money_checks.statement_header)

    @property
    def tables(self) -> list[Table]:
        if self._tables is None:
            self._tables = tables(self.lines)
        return self._tables

    @property
    def rows(self) -> dict[int, tuple[Table, Row]]:
        """line (from 1) -> the table and the row it belongs to."""
        if self._rows is None:
            self._rows = {n: (t, r) for t in self.tables for r in t.rows for n in r.lines()}
        return self._rows

    def above(self, line: int) -> tuple[range, Table | None]:
        """What stands above the table a line (from 1) belongs to: the lines after the table before it, and that table."""
        hit = self.rows.get(line)
        first = (hit[0].head or hit[0].rows[0].line) if hit else line
        before = next((t for t in reversed(self.tables) if t.rows[-1].line < first), None)
        return range(before.rows[-1].lines()[-1] + 1 if before else 1, first), before

    @property
    def records(self) -> list[Record]:
        if self._records is None:
            self._records = records(self.lines, set(self.rows) | {t.head for t in self.tables})
        return self._records

    def record_at(self, line: int) -> Record | None:
        """The record of 'Name: value' lines a line (from 1) belongs to."""
        if self._at is None:
            self._at = {n: r for r in reversed(self.records) for n in range(r.first, r.last + 1)}
        return self._at.get(line)

    @property
    def pairs(self) -> list[Pair]:
        """Every 'Name: value' of the document in order, also a single one, with the lines that go on under it."""
        if self._pairs is None:
            inside = {n: r for r in self.records for n in range(r.first, r.last + 1)}
            heads, self._pairs, seen = {t.head for t in self.tables}, [], set()
            for n, ln in enumerate(self.lines, 1):
                if r := inside.get(n):
                    if id(r) not in seen:
                        seen.add(id(r))
                        self._pairs += r.pairs
                elif n not in self.rows and n not in heads:
                    self._pairs += pairs_in(ln, n)
        return self._pairs

    def amounts_above(self, line: int) -> list[Pair]:
        """The fields above a line that name an amount: of the one payment a list of its approvals stands under."""
        return [p for p in self.pairs if p.line < line and (p.field == "amount" or _TOTAL.fullmatch(title_key(p.key)))]
