# Payroll-exportspecificatie

## Doel

Het MVP levert één CSV en één Excelbestand met dezelfde regels. De CSV gebruikt puntkomma’s en een UTF-8-BOM, zodat Nederlandse Excel-installaties namen correct openen. Begintekens die spreadsheetformules kunnen starten worden geneutraliseerd.

## Selectieregels

Een urenregel wordt alleen meegenomen wanneer:

- de dienst binnen de gekozen periode valt;
- de werkgever heeft goedgekeurd;
- de werknemer heeft geaccordeerd;
- de regel niet eerder is geëxporteerd.

De export en vergrendeling gebeuren in één databasetransactie. Elke urenregel kan daardoor maar aan één exportitem zijn gekoppeld.

## Kolommen

| Kolom | Betekenis |
|---|---|
| `payroll_employee_number` | uniek nummer bij payroller |
| `employee_name` | controleveld naam |
| `employer_code` | payrollklantcode of interne klantcode |
| `employer_name` | controleveld opdrachtgever |
| `work_date` | datum van de start van de dienst |
| `actual_start` / `actual_end` | lokale tijden Europe/Amsterdam |
| `break_minutes` | onbetaalde pauze |
| `hours` | berekende uren met twee decimalen |
| `hourly_wage` | vastgelegd bruto uurloon van plaatsing |
| `billing_multiplier` | standaard 2,30, historisch per plaatsing |
| `billing_rate` | uurloon × multiplier |
| `job_title` | functie |
| `work_location` | standplaats |

## Voor aansluiting op de echte payroller

Vraag vóór livegang een officiële importspecificatie en minimaal drie testbestanden aan. Leg vast:

- verplichte codes, datumnotatie, decimaalteken en afronding;
- normale uren, toeslaguren, overwerk, feestdagen, verlof en ziekte;
- kostenplaatsen, projectcodes en cao-/looncodes;
- correctie- en annuleringsregels;
- beveiligd transport, bevestiging en foutretour;
- cut-offtijden en wie een afgekeurde regel oplost.

Pas daarna de generieke exportmapper aan. Tot dat moment is de huidige export een werkend eindstation voor proefverwerking, geen garantie dat een specifieke payroller hem zonder mapping importeert.
