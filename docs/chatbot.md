# AI-chatt för mätdata

Chatten ger svar om simulerade badvattenmätningar. Gäster kan fråga om det senaste publika mätvärdet. Inloggade användare kan dessutom fråga om historik, avvikelser och misstänkta sensorfel, och deras svar sparas i en privat chatthistorik. Öppna **Fråga om mätvärden** på dashboarden och skriv en fråga eller välj ett exempel. Svaret visar vald period, källmätningar och om en modell bidrog till svaret.

## Starta lokalt

Använd en separat lokal testkopia med egen databas. Aktivera projektets virtuella Python-miljö och kör följande från projektroten i PowerShell. Kör `createsuperuser` en gång om testdatabasen saknar ett konto.

```powershell
ollama pull llama3.2:3b
$env:AI_ENABLED = '1'
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:OLLAMA_MODEL = 'llama3.2:3b'
$env:AI_TIMEOUT = '60'
$env:EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
python backend/manage.py migrate
python backend/manage.py createsuperuser
python backend/manage.py runserver 127.0.0.1:8002
```

Ett första modellanrop kan ta längre tid medan Ollama laddar modellen. E-postinställningen ovan gäller den här PowerShell-terminalen. Om du kör `createsuperuser` i en annan terminal, sätt `EMAIL_BACKEND` där också.

Låt Django fortsätta köra. Öppna en andra PowerShell-terminal med den virtuella miljön aktiv och spela upp 24 mätningar från det lokala datasetet.

```powershell
$env:SENSOR_API_URL = 'http://127.0.0.1:8002/api/readings/'
Set-Location sensor
python -m sensor_sim --transport http --offline --count 24 --interval 1
```

## Skriv en fråga i webbläsaren

1. Öppna [dashboarden på port 8002](http://127.0.0.1:8002/) och prova gästfrågan om senaste mätvärde.
2. Logga in med ditt lokala testkonto, öppna **Fråga om mätvärden** och prova de fyra exempelfrågorna.
3. Kontrollera märkningen, perioden och **Källmätningar (UTC)** mot mätdata. Öppna även **Min chatthistorik**, hämta ett eget svar som text och verifiera att en annan användare inte ser det.
4. Prova tangentbordsflödet, språkbyte och att ett gästsvar kan sparas efter inloggning utan att frågan körs igen.

[API-testformuläret](http://127.0.0.1:8002/api/ai/chat/?format=api) visar råsvaret för felsökning. `HTTP 405` är väntat vid öppning med GET. Välj **application/json** och skicka till exempel `{"question":"Vad är senaste temperaturen vid Ohio Street Beach?"}` med **POST**.

| Prova | Förväntat resultat |
| --- | --- |
| Senaste temperaturen vid Ohio Street Beach | En källa med rätt mätpunkt, temperatur, enhet och tid. |
| Hur har turbiditeten vid Ohio Street Beach förändrats de senaste sju dagarna? | Första och sista mätvärde, riktning och antal i urvalet |
| Vilka mätningar av turbiditet vid Ohio Street Beach låg över gränsvärdet det senaste dygnet? | Skilda resultat för sparade gränsöverskridanden och statistiska avvikelser |
| Varför flaggades den senaste turbiditetsmätningen vid Ohio Street Beach? | Svaret visar den sparade orsaken om det finns en bedömning om misstänkt sensorfel. |
| Samma fråga med Ollama aktiverat | Märkningen **AI-genererad** visas när en validerad modellförklaring används. |
| Samma fråga efter omstart med `$env:AI_ENABLED = '0'` | **Automatiskt svar** med samma källor och mätvärden. |
| Gästchatten, senaste mätvärde | Svar med senaste publika mätning och en länk för att logga in och spara svaret |
| Gästchatten, historik eller sensorfel | Uppmaning att logga in; inga privata bedömningar eller historiska källor lämnas ut |
| Det inloggade API:t i ett privat webbläsarfönster | HTTP 403 |

Om `stale` är `true` överstiger den senaste mätningen i urvalet plattformens åldersgräns. Kör simulatorn igen för att prova med färska värden. Ett kort uppspelat urval ger inte nödvändigtvis avvikelser eller sensorfelsmarkeringar. Tidpunkterna avser simulatorns sändning av datasetvärden. De avser inte aktuella mätningar på plats. Chattsvar är ingen myndighetsbedömning av badsäkerhet. Vid badsäkerhetsfrågor hänvisar chatten till [Chicago Park District](https://www.chicagoparkdistrict.com/beach-faqs).

## API och begränsningar

`POST /api/ai/chat/` kräver en aktiv Django-session och CSRF-token. `POST /api/ai/chat/guest/` är tillgängligt utan konto men är CSRF-skyddat, begränsat till tio anrop per minut och till frågor om senaste mätvärde. För egna webbklienter ska token skickas med rubriken `X-CSRFToken`.

- `question` är obligatoriskt och får vara 1–400 tecken. `sensor_id` och `metric` (`temperature` eller `turbidity`) är valfria. En fråga gäller en mätpunkt och en mätstorhet. Vid oklar plats eller period ber API:t om en precisering. Felaktiga JSON-fält och datumformat ger HTTP 400.
- Ange en relativ period som ”senaste två timmarna” eller skicka både `start` och `end` i ISO 8601. Använd en av metoderna per fråga. Tider utan tidszon tolkas som UTC. Båda intervallgränserna ingår, och svaret redovisar tiden i UTC. En fråga om den senaste mätningen inom en period returnerar bara den senaste träffen.
- Historikfrågor täcker högst 30 dagar och de senaste 200 matchande mätningarna. `coverage.truncated` visar om urvalet har begränsats. Historikens förändring avser första och sista mätvärdet i urvalet och kräver minst två mätningar med samma enhet. Vid fler än 500 kända kombinationer av sensor och mätstorhet behöver du ange `sensor_id`.
- `facts` refererar till `sources` via mätningarnas id. Ett gränsöverskridande bygger på sparad status och den sparade gränsen när den finns. Statistiska avvikelser och misstänkta sensorfel hämtas från sparade bedömningar. Samma mätning kan ha både en gränsstatus och en bedömning.
- Django validerar mätpunkt, mätstorhet och period. Ollama kan tolka mätfrågor som inte matchar de fasta frågemönstren, till exempel ”När avlästes temperaturen vid Ohio Street Beach?”. En historik-, avvikelse- eller sensorfelsfråga utan entydig period behöver förtydligas. Modellen kan inte ange en egen mätpunkt eller period.
- Ollama väljer relevanta påståenden för förklaringen, som skillnaden mellan två källvärden, tiden mellan dem eller hur mycket ett värde låg över den sparade gränsen. Django beräknar dessa påståenden, kopplar dem till källmätningar och bygger den lokaliserade texten efter att ha kontrollerat alla referenser. Endast referenser till förberedda påståenden godtas i modellsvaret.
- Inloggade frågor och svar sparas i `ChatExchange` och filtreras alltid på aktuell användare. Nedladdning av svar gör samma ägarkontroll. Ett gästsvar hålls tillfälligt i sessionen i högst 30 minuter och sparas först efter en lyckad inloggning; högst fyra väntande gästsvar behålls per session.
- Ollama får bara godkända mätord från frågan samt avgränsade fakta. Råa frågor och kontouppgifter stannar i Django. Chatten använder högst ett samtidigt modellanrop per serverprocess samt `AI_TIMEOUT` och `AI_COOLDOWN_SECONDS`. En fråga kan behöva ett anrop för tolkning och ett för förklaring. Vid avstängd eller upptagen modell, timeout eller ogiltigt modellsvar används databaserad reservtext när det finns underlag.

## Automatiska tester

Kör från projektroten med den virtuella miljön aktiv. Testerna använder en separat testdatabas, egna mätvärden och mockad Ollama.

```powershell
$env:EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
python backend/manage.py test monitoring.tests.test_ai_chat monitoring.tests.test_history_api monitoring.tests.test_history_pdf
node --test backend/monitoring/tests/measurement_chat.test.cjs
```

CI använder mockad Ollama i Django-testerna. De kontrollerar bland annat rätt sensor vid lika värden, intervall och 200-radersgränsen, felaktiga fakta, gästbegränsning, privat historik, återupptaget gästsvar, CSRF och reservläge. JavaScript-testerna kontrollerar bland annat textåtergivning, säkra åtgärdslänkar, kopiering, frekvensfel, visning av period och källor, spärr mot dubbla anrop och återhämtning efter fel i en simulerad klientmiljö.

## Lokal genomgång med riktig Ollama

Den 2 december 2026 kördes dashboarden från `development` (`5bb825b`) i Chromium 158 på Windows med lokal `llama3.2:3b`. En separat testdatabas innehöll sex kontrollerade mätningar för Ohio Street Beach och Rainbow Beach. Två mätpunkter hade samma temperatur och två hade samma turbiditet, med olika tidsstämplar. Alla fyra frågorna ställdes mot samma testdata.

| Språk och fråga | Verifierat faktastöd | Tid till synligt svar |
| --- | --- | ---: |
| Svenska, senaste temperatur | Ohio, 22,7 °C, rätt källtid trots att Rainbow hade samma värde | 4,60 s |
| Svenska, historik | Tre källor i sjudagarsperioden, 10,0 → 41,7 NTU och skillnaden +31,7 NTU | 1,11 s |
| Svenska, avvikelse | 41,7 NTU var 9,7 NTU över den sparade gränsen 32,0 NTU. Den statistiska avvikelsen visades separat. | 0,30 s |
| Svenska, misstänkt sensorfel | 41,7 NTU med sparad orsak ”Orimligt hopp”. Formuleringen angav en misstanke. | 0,27 s |
| Engelska, historik | Samma tre källor och ökningen 31.7 NTU | 1,91 s |
| Tyska, historik | Samma tre källor och ökningen 31,7 NTU | 2,30 s |

Alla sex svar markerades som modellbaserade. Värden, enheter, sensorer och exakta tidsstämplar jämfördes med databasen. Intervallgränser och källistor kontrollerades i svaret. Vid läsgranskningen gick det att skilja förändring i mätvärden, sparat gränsöverskridande och misstänkt sensorfel. Tiderna mättes från sändning till synligt svar i denna körning och varierar mellan frågor och datorer.

Tangentbordsflödet, inklusive synlig fokusmarkering och öppning av källor, kontrollerades vid 320 px. Engelska och tyska kontrollerades vid 768 respektive 1440 px. Direktanrop som utloggad och utan CSRF-token gav HTTP 403. Två ändringsförsök gav `read_only`. Mätvärden, bedömningar, larm och meddelanden jämfördes före och efter och var identiska. E-posten var konfigurerad till minnet under genomgången.

I en separat webbläsarkontroll vid 390 × 844 px återgavs skriptlik text i fråga, svar och källor ordagrant. Den kontrollen använde ett simulerat API-svar. Efteråt verifierades ett riktigt historiksvar och öppning av dess tre källor med emulerad pekskärm.
