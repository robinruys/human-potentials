# Productie en livegang

## Aanbevolen architectuur voor 250 werknemers / 50 opdrachtgevers

```mermaid
flowchart LR
    U[Gebruiker] --> WAF[DNS + WAF + TLS]
    WAF --> APP[Django webservice, minimaal 2 instanties]
    APP --> DB[(Beheerde PostgreSQL EU)]
    APP --> OBJ[(Private objectopslag EU)]
    APP --> CACHE[(Gedeelde cache/rate limiter)]
    APP --> MAIL[E-mailleverancier]
    APP --> MON[Monitoring + beveiligingsalerts]
    APP --> PAY[Payroll-export / latere API]
```

De code gebruikt lokaal SQLite en private schijfopslag. Voor productie gebruikt u PostgreSQL en private objectopslag; twee app-instanties voorkomen dat één proces de hele dienst onderbreekt. Bij deze omvang is zware microservice-architectuur niet nodig.

## Omgevingen

- **lokaal:** fictieve data, SQLite, console-e-mail;
- **acceptatie:** productieachtige configuratie, alleen testdata, payrolltests;
- **productie:** eigen database, opslag, domein, secrets, monitoring en back-ups.

Kopieer `.env.example` nooit één-op-één. Maak unieke secrets, beperk netwerktoegang en beheer variabelen via de secret manager van de hoster.

## Releaseprocedure

1. Maak geautomatiseerde databaseback-up/snapshot.
2. Bouw exact uit de vastgezette commit en installeer `requirements.txt`.
3. Voer `python manage.py check --deploy` en alle tests uit.
4. Voer `python manage.py migrate --noinput` uit.
5. Voer `python manage.py collectstatic --noinput` uit.
6. Start met `gunicorn config.wsgi:application --workers 3 --timeout 60` op Linux.
7. Controleer `/health/`, login, 2FA, roltoegang, upload/download en een proefexport.
8. Monitor fouten en prestaties; houd een geteste rollbackprocedure beschikbaar.

## Database en bestanden

- Gebruik `DATABASE_URL` voor PostgreSQL en eis TLS naar de database.
- Maak dagelijks back-ups met point-in-time recovery; bewaar een kopie in een apart account/project.
- Private bestanden mogen niet via een openbare `/media/`-route worden aangeboden.
- De huidige lokale file backend moet vóór multi-instance-productie worden vervangen door een private objectstorage-backend met korte signed URLs of streaming via Django.
- Voeg antivirus/quarantaine toe voordat een upload downloadbaar wordt.

## E-mail en accountrecovery

Configureer `DEFAULT_FROM_EMAIL`, `ACCOUNTS_FROM_EMAIL` en alle `EMAIL_*`-variabelen uit `.env.example` met de gegevens van een echte SMTP-provider. `ACCOUNTS_FROM_EMAIL` moet in productie `Human Potentials <accounts@humanpotentials.nl>` zijn. Welkomstmails, wachtwoordherstel, planningsmeldingen en factuurmeldingen worden vanaf dit afzenderadres verstuurd.

Voeg in Render bij **Web Service → Environment** minimaal deze waarden toe:

| Sleutel | Voorbeeld |
|---|---|
| `ACCOUNTS_FROM_EMAIL` | `Human Potentials <accounts@humanpotentials.nl>` |
| `EMAIL_BACKEND` | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST` | SMTP-host van de e-mailprovider |
| `EMAIL_PORT` | `587` |
| `EMAIL_HOST_USER` | SMTP-gebruikersnaam |
| `EMAIL_HOST_PASSWORD` | SMTP-wachtwoord of app-wachtwoord |
| `EMAIL_USE_TLS` | `1` |

Test na iedere deploy zowel één nieuw account als één aanvraag via **Wachtwoord vergeten**. Controleer dat de afzender `accounts@humanpotentials.nl` is. Configureer daarnaast SPF, DKIM en DMARC voor het verzenddomein. De wachtwoordherstellink onthult niet of een account bestaat. Een 2FA-reset blijft een beheeractie en vereist een apart identiteitscontroleproces.

## Go-live poorten

Ga pas live wanneer elk punt “ja” is:

- contractuele rollen Human Potentials/payroller/opdrachtgever juridisch gevalideerd;
- Wtta/WAADI- en vreemdelingenrechtelijke analyse afgerond;
- DPIA, privacyverklaring, register en verwerkersovereenkomsten gereed;
- importspecificatie van payroller getest en schriftelijk geaccepteerd;
- private EU-hosting, back-ups én restore-test gereed;
- malwarecontrole, monitoring, alerts en incidentprocedure actief;
- penetratie- en autorisatietest zonder open kritieke/hoge bevindingen;
- productieaccounts individueel, 2FA actief, demoaccounts verwijderd;
- support-, correctie-, verzuim- en offboardingproces toegewezen aan echte personen.

## Nog te integreren

- echte payroll-API/SFTP en foutretour/status;
- correctie-/delta-export voor reeds verzonden uren;
- gekwalificeerde e-signatureleverancier indien de juridische bewijskracht dat vereist;
- arbodienst/herstelmelding;
- professionele taalcontrole door moedertaalsprekers en een toegankelijkheidsaudit;
- herinneringen voor open goedkeuringen en documentvervaldatum (nieuwe diensten, betwiste uren en facturen hebben al portaalmeldingen);
- automatische bewaartermijnen/export/verwijdering voor AVG-verzoeken.
