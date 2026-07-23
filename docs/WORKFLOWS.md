# Rollen en workflows

## Rollenmatrix

| Onderdeel | Admin | Intercedent | Werkgever | Flexwerker |
|---|---:|---:|---:|---:|
| Kandidaten en ATS-status | alles | beheren | alleen werkprofiel van eigen plaatsing | eigen gegevens |
| Vertrouwelijke kandidaatdata | alles | gemaskeerd/bevoegd | nee | eigen aangevraagde documenten |
| CRM en contactmomenten | alles | beheren | nee | nee |
| Klanten, contacten en vestigingen | alles | beheren | eigen organisatie | nee |
| Vacatures en matching | alles | beheren | personeelsvraag/voortgang | eigen plaatsing |
| Weekplanning | alles | inzage via plaatsingen | eigen flexwerkers plannen | eigen rooster bekijken |
| Uren | corrigeren/exporteren | operationele inzage | eerst goedkeuren | daarna accorderen/betwisten |
| Verlof | alles | beoordelen | goedgekeurd verlof in weekplanning | aanvragen/intrekken |
| Verzuim | alles | operationele opvolging | melden zonder medische data | via persoonlijk contact |
| Documenten | alle categorieën | kandidaatdossier | toegestane klant-/plaatsingsdocumenten | loonstukken, contract en upload |
| Accounts en 2FA-reset | beheren | nee | eigen login | eigen login |
| Compliance/payroll/audit | eindcontrole | dossieraanlevering | contractstatus | eigen stukken |

## Vijf hoofdonderdelen

- Intercedent: overzicht, kandidaten, klanten, vacatures en matching.
- Flexwerker: overzicht, weekplanning, verlof, uren en documenten.
- Werkgever: overzicht, flexwerkers, weekplanning, uren/verzuim en aanvragen/documenten.
- Admin: overzicht, compliance, uren/payroll, documenten en toegang/audit.

## 1. Accountlevenscyclus

1. Admin maakt een uitnodiging voor intercedent, werkgever of flexwerker. Een werkgever moet aan precies één organisatie gekoppeld zijn.
2. De link wordt alleen gehasht opgeslagen, is eenmalig en verloopt na 72 uur.
3. De gebruiker kiest een sterk wachtwoord en activeert TOTP-2FA.
4. Bij iedere nieuwe sessie zijn wachtwoord en een niet-herbruikbare tweede factor nodig.
5. Een admin kan een account blokkeren of 2FA resetten na identiteitscontrole via een vooraf bekend tweede kanaal.
6. Vertrekkers worden dezelfde dag geblokkeerd. Het dossier volgt daarna het bewaarbeleid.

Gebruik individuele accounts; nooit één gedeeld intercedent- of werkgeversaccount.

## 2. Kandidaat en ATS

```mermaid
stateDiagram-v2
    [*] --> Nieuw
    Nieuw --> Intake
    Intake --> Documenten_compleet
    Documenten_compleet --> Werkgerechtigd
    Werkgerechtigd --> Beschikbaar
    Beschikbaar --> Voorgesteld
    Voorgesteld --> Geplaatst
    Geplaatst --> Actief
```

De intercedent beheert per kandidaat identiteit volgens document, geboorte/nationaliteit, COA-locatie en bereikbaarheid, beschikbaarheid, reisafstand, ervaring, functieprofiel en relevante dossierdata. BSN komt pas in beeld wanneer de wettelijke/contractuele werkgeversgrondslag bestaat; IBAN pas uiterlijk vóór verloning. W-document voor- en achterzijde blijven afgeschermd voor opdrachtgevers.

Elke statuswijziging wordt geaudit. “Werkgerechtigd” mag alleen worden gezet nadat een bevoegd persoon de toepasselijke verblijfs-/werkregel en eventuele TWV heeft gecontroleerd. Een systeemstatus vervangt die inhoudelijke controle niet.

## 3. CRM, klant en vacature

1. Intercedent registreert de organisatie als lead, legt sectoren, tarief, vestigingen en contactpersonen vast.
2. Contactmomenten hebben type, datum, onderwerp, interne notitie en optionele opvolgdatum.
3. De klantfase loopt van lead via contact/gekwalificeerd/voorstel naar klant of slapend.
4. Een personeelsvraag of vacature bevat functie, sector, locatie, uren, startdatum, taal voor veilig werk, ploeg en eisen.
5. Vrije CRM-tekst bevat geen medische informatie, volledige ID-gegevens, BSN of discriminatoire selectiecriteria.

## 4. Matching en plaatsing

1. Intercedent selecteert alleen kandidaten die juridisch én operationeel inzetbaar zijn.
2. Matching gebruikt functie-fit, ervaring, beschikbaarheid, werktijden, vervoer/reistijd en taal die noodzakelijk is voor veilig werken.
3. Nationaliteit of vluchtelingenstatus is geen commercieel selectiekenmerk; deze gegevens worden alleen gebruikt voor noodzakelijke juridische controles.
4. Bij voorstel verandert de kandidaatstatus naar voorgesteld. Bij geaccepteerde plaatsing volgen geplaatst en bij start actief.
5. De plaatsing bewaart opdrachtgever, functie, standplaats, start/einde, contractstatus, uurloon en multiplier 2,30.
6. Alleen een actieve plaatsing kan worden ingepland.

## 5. Planning, verlof en uren

```mermaid
stateDiagram-v2
    [*] --> Gepland: werkgever/admin maakt dienst
    Gepland --> Werkgever_goedgekeurd: dienst voorbij en werkgever bevestigt tijd
    Werkgever_goedgekeurd --> Dubbel_goedgekeurd: flexwerker accordeert
    Werkgever_goedgekeurd --> Betwist: flexwerker geeft reden
    Betwist --> Gecorrigeerd: admin corrigeert met reden
    Gecorrigeerd --> Werkgever_goedgekeurd: werkgever keurt opnieuw
    Dubbel_goedgekeurd --> Geëxporteerd: admin maakt payroll-export
    Geëxporteerd --> [*]: regel vergrendeld
```

- Werkgever en flexwerker hebben ieder een weekrooster met vorige/volgende week.
- De flexwerker vraagt verlof of niet-beschikbaarheid aan; intercedent/admin keurt goed of wijst af.
- Goedgekeurd verlof verschijnt in de relevante weekplanning.
- Een correctie vóór export wist beide akkoorden. Na export is een apart, met de payroller afgestemd delta-correctieproces nodig.

## 6. Verzuim

De werkgever registreert alleen werknemer, eerste ziektedag, eventueel verwachte operationele terugkeer en een korte niet-medische notitie. Diagnose, behandeling, medicatie en klachten horen niet in dit systeem of CRM. Richt vóór productie herstelmelding en overdracht naar payroller/arbodienst in.

## 7. Documenten en ondertekening

- Admin uploadt loonstroken, jaaropgaven, werkcontracten, inleenovereenkomsten en overige dossiers.
- Intercedent uploadt kandidaatdocumenten met zichtbaarheid `staff`.
- Werkgever krijgt alleen expliciet toegestane klant-/plaatsingsdocumenten.
- Flexwerker ziet eigen contract en loonstukken en kan aangevraagde documenten beveiligd uploaden.
- Ondertekening registreert identiteit, tijdstip, IP, user-agent en bestandshash. Dit is auditbewijs, geen automatische gekwalificeerde elektronische handtekening.

## 8. Payroll

1. Admin kiest een periode.
2. Alleen dubbel geaccordeerde, niet eerder geëxporteerde uren worden geselecteerd.
3. CSV en Excel worden gemaakt, gehasht, geaudit en de uren worden vergrendeld.
4. Admin verstuurt het bestand via het afgesproken beveiligde kanaal naar de externe payroller.
5. Admin vergelijkt fout-/acceptatierapport met exportnummer, regelaantal en totaaluren.
6. Een volgende integratiefase registreert verzonden/geaccepteerd/afgekeurd en ondersteunt delta-exports.
