# Product- en bedrijfsmodel

## Positionering

Human Potentials bemiddelt en begeleidt productiemedewerkers voor opdrachtgevers rond Hoofddorp. Het externe payrollbedrijf is de juridisch werkgever. Human Potentials beheert de commerciële en operationele keten: aanvraag, matching, dossiercontrole, plaatsing, planning, begeleiding, urencontrole, documenten en aanlevering aan de payroller.

De belofte aan opdrachtgevers is concreet: betrouwbare matching, persoonlijke begeleiding en operationele ontzorging. Juridische taken worden alleen als eigen verantwoordelijkheid gecommuniceerd wanneer dat contractueel én juridisch is vastgesteld.

## Verdienmodel

- Factuurtarief per plaatsing: `bruto uurloon × 2,30`.
- Voorbeeld: €15,25 × 2,30 = €35,08 per uur.
- Het systeem bewaart uurloon, multiplier en berekend tarief per plaatsing zodat historische afspraken niet veranderen als een standaardtarief later wijzigt.
- Leg met de payroller vast welke kosten in de factor zitten: loon, reserveringen, werkgeverslasten, payrollfee, verzuimrisico, pensioen, verzekeringen en marge.
- No-cure-no-pay kan gelden voor de werving/match, maar definieer schriftelijk wanneer een plaatsing als “cure” telt en welke uren of introducties daarna factureerbaar zijn.

## Doelgroep en uitrol

1. Productiebedrijven binnen circa 60 minuten reizen van Hoofddorp.
2. Valideren tot 30 actieve uitzendkrachten met stabiele kwaliteit en marge.
3. Uitrollen naar andere regio’s in Noord-Holland.
4. Daarna gefaseerd naar de rest van Nederland.

Het huidige datamodel en de webarchitectuur zijn ruim voldoende voor 250 actieve werknemers en 50 opdrachtgevers, mits productie PostgreSQL, goede indexen, monitoring en private objectopslag worden gebruikt.

## Validatiedoelen voor de eerste 30 plaatsingen

Meet ten minste:

- tijd van aanvraag tot eerste voorstel en tot start;
- percentage voorstellen dat wordt geplaatst;
- opkomst op de eerste werkdag;
- retentie na 1, 4 en 12 weken;
- percentage uren zonder correctie en tijd tot dubbele goedkeuring;
- ziekteverzuim op operationeel niveau, zonder medische diagnose;
- bruto marge per gewerkt uur na alle payrollkosten;
- dossiercompleetheid vóór de eerste dienst;
- tevredenheid van werkgever én werknemer.

Een gezonde opschaalbeslissing vereist niet alleen 30 actieve mensen, maar ook herhaalbare acquisitie, positieve marge, beheerste compliance en een operationeel team dat uitzonderingen aankan.

## Hoofdobjecten in het systeem

```mermaid
erDiagram
    ORGANIZATION ||--o{ USER : werkgeversaccounts
    USER ||--o{ ORGANIZATION : intercedent_verantwoordelijk
    USER ||--o| EMPLOYEE_PROFILE : werknemersaccount
    ORGANIZATION ||--o{ ORGANIZATION_CONTACT : contactpersonen
    ORGANIZATION ||--o{ ORGANIZATION_BRANCH : vestigingen
    ORGANIZATION ||--o{ CRM_INTERACTION : klantcontact
    EMPLOYEE_PROFILE ||--o{ CRM_INTERACTION : kandidaatcontact
    ORGANIZATION ||--o{ STAFF_REQUEST : vraagt
    EMPLOYEE_PROFILE ||--o{ PLACEMENT : wordt_geplaatst
    ORGANIZATION ||--o{ PLACEMENT : ontvangt
    PLACEMENT ||--o{ SHIFT : planning
    SHIFT ||--o| TIME_ENTRY : gewerkte_uren
    EMPLOYEE_PROFILE ||--o{ AVAILABILITY : beschikbaarheid
    EMPLOYEE_PROFILE ||--o{ LEAVE_REQUEST : verlof
    PLACEMENT ||--o{ DOCUMENT : dossier
    TIME_ENTRY ||--o| PAYROLL_EXPORT_ITEM : exportregel
    PAYROLL_EXPORT ||--o{ PAYROLL_EXPORT_ITEM : bevat
```

## Eigenaarschap

| Onderwerp | Admin | Intercedent | Opdrachtgever | Flexwerker | Payroller |
|---|---|---|---|---|---|
| Personeelsvraag en planning | toezicht | matching/regie | invoer/goedkeuring | inzage | — |
| Matching en begeleiding | toezicht | eigenaar | feedback | deelname | — |
| Dossiercontrole | compliance-eindcontrole | dossieropbouw | benodigde bedrijfsinfo | eigen documenten | werkgeverscontrole volgens contract |
| Uren | uitzonderingen/correcties | operationele opvolging | eerste akkoord | tweede akkoord | loonverwerking |
| Contract/juridisch werkgeverschap | controle/coördinatie | operationele begeleiding | inleenafspraken | ondertekening | eindverantwoordelijk volgens contract |
| Payroll-export | maken/controleren | dossier compleet houden | — | — | importeren/accepteren |

Deze tabel is een operationeel voorstel; de definitieve verantwoordelijkheden horen in de contracten met opdrachtgever en payroller.
