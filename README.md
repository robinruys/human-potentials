# Human Potentials

Werkend MVP voor de operationele uitvoering van Human Potentials: productiepersoneel rond Hoofddorp, met een extern payrollbedrijf als juridisch werkgever.

## Wat werkt

- vier strikt gescheiden rollen: admin, intercedent, werkgever en flexwerker;
- automatische welkomstmail met tijdelijke activatiecode, sterke wachtwoorden, verplicht TOTP-2FA, herstelcodes en wachtwoordherstel;
- ATS-kandidatenbeheer met de volledige statuspijplijn, afgeschermde identiteitsvelden en dossiercontrole;
- CRM voor opdrachtgevers en kandidaten, inclusief contactmomenten, opvolging, contactpersonen en vestigingen;
- vacatures, personeelsaanvragen, matching en gesynchroniseerde plaatsingen;
- overzichtelijke weekplanning met betrouwbare repeterende diensten, portaal- en e-mailmeldingen, verlof, ziekteverzuim zonder medische gegevens en beschikbaarheid;
- urenworkflow: werkgever keurt eerst goed, werknemer accordeert daarna;
- administratieve correctie vóór export, met nieuwe goedkeuring door beide partijen;
- een intercedentagenda met automatische start-, eerste-week- en 30-dagenchecks, verzuim- en klantopvolging;
- werknemersprofielbeheer, factuurmeldingen en gecontroleerde accountverwijdering;
- afgeschermde documenten, rolgebonden download en bewijsregistratie van ondertekening;
- CSV- en Excel-export voor de payroller, waarna urenregels worden vergrendeld;
- tariefberekening `uurloon × 2,30`;
- auditlog van belangrijke toegang en wijzigingen.
- taalkeuze op de publieke website en in het flexwerkersportaal voor Nederlands, Engels, Arabisch, Oekraïens, Somalisch en Farsi;
- automatische rechts-naar-links-weergave voor Arabisch en Farsi.
- versleutelde opslag en gemaskeerde weergave van BSN en IBAN;
- compliance-dashboard met documentverloop, ontbrekende controles en bewaartermijnreview.

Het MVP is ontworpen voor circa 250 actieve werknemers en 50 opdrachtgevers. Productiehosting, malwarecontrole op uploads, aansluiting op de echte payroller en een gekwalificeerde e-signatureleverancier zijn bewust externe productiestappen.

## Lokaal starten op Windows

```powershell
cd human-potentials
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py runserver
```

Open daarna `http://127.0.0.1:8000`. Elk demoaccount stelt bij de eerste login zijn eigen 2FA in.

De taal kan op de publieke website en in het flexwerkersportaal rechtsboven worden gekozen. De keuze wordt een jaar in de browser onthouden en bij het flexwerkersaccount opgeslagen. Admin, intercedent en werkgever werken bewust in één Nederlandse operationele taal. Namen, adressen, vrije tekst en geüploade documenten worden niet automatisch vertaald.

| Rol | Account | Demowachtwoord |
|---|---|---|
| Admin | `admin@humanpotentials.nl` | `Demo-Human-2026!` |
| Intercedent | `intercedent@humanpotentials.nl` | `Demo-Human-2026!` |
| Werkgever | `planner@vandermeerproductie.nl` | `Demo-Human-2026!` |
| Werknemer | `samira@humanpotentials.nl` | `Demo-Human-2026!` |

Deze gegevens zijn uitsluitend voor lokaal testen. Verwijder alle demoaccounts vóór een productie- of acceptatieomgeving.

## Controleren

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
```

Voor de Django-productiecontrole:

```powershell
$env:DJANGO_DEBUG='0'
$env:DJANGO_SECRET_KEY='een-unieke-lange-productiesleutel'
$env:HP_FIELD_ENCRYPTION_KEY='een-tweede-unieke-lange-sleutel'
$env:DJANGO_ALLOWED_HOSTS='portaal.humanpotentials.nl'
.\.venv\Scripts\python.exe manage.py check --deploy
```

## Documentatie

- [Product en bedrijfsmodel](docs/PRODUCT_BLUEPRINT.md)
- [Rollen en workflows](docs/WORKFLOWS.md)
- [Privacy en beveiliging](docs/SECURITY_PRIVACY.md)
- [Payroll-exportspecificatie](docs/PAYROLL_EXPORT_SPEC.md)
- [Productie en livegang](docs/DEPLOYMENT.md)

## Belangrijke grens

De applicatie ondersteunt de operatie, maar bewijst op zichzelf geen juridische compliance. Laat de gekozen constructie met de payroller, de toepasselijkheid van de Wtta/WAADI, inleenvoorwaarden, vreemdelingenrecht, TWV-proces, cao, AVG-documentatie en digitale ondertekening vóór livegang toetsen door gespecialiseerde adviseurs.
