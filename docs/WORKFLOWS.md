# Rollen en workflows

## Rollenmatrix

| Onderdeel | Admin | Werkgever | Werknemer |
|---|---:|---:|---:|
| Alle opdrachtgevers/werknemers zien | ja | alleen eigen plaatsingen | alleen zichzelf |
| Personeelsaanvraag | beheren | aanmaken/inzien | nee |
| Plaatsing koppelen en tarief vastleggen | ja | status inzien | status inzien |
| Planning | alles maken/wijzigen | eigen plaatsingen maken/wijzigen | bekijken |
| Uren | zien/corrigeren/exporteren | eerst goedkeuren | daarna accorderen/betwisten |
| Verzuim | alles inzien | melden voor eigen plaatsing | via operationeel contact |
| Documenten | uploaden/toewijzen/downloaden | toegestane documenten/ondertekenen | uploaden, toegestane documenten downloaden/ondertekenen |
| Accounts | uitnodigen/blokkeren/2FA resetten | eigen login | eigen login |
| Auditlog | ja | nee | nee |

## 1. Accountlevenscyclus

1. Admin maakt een uitnodiging met e-mail, naam, rol en eventueel opdrachtgever.
2. De eenmalige link wordt gehasht opgeslagen en verloopt na 72 uur.
3. Gebruiker kiest een wachtwoord van minimaal 12 tekens.
4. Gebruiker koppelt een authenticator-app en bewaart eenmalige herstelcodes.
5. Bij iedere nieuwe sessie zijn wachtwoord en 2FA nodig.
6. Bij verlies van een telefoon reset een admin 2FA na identiteitscontrole buiten het systeem.
7. Bij vertrek blokkeert de admin het account; dossiers blijven bewaard volgens het bewaarbeleid.

Voor productie: leg een formeel proces vast voor identiteitscontrole bij een 2FA-reset, periodieke controle van actieve accounts en directe offboarding.

## 2. Opdrachtgever en personeelsaanvraag

1. Admin maakt de opdrachtgever aan en registreert klant-/payrollcode, contact en contractstatus.
2. Een werkgever krijgt een account dat uitsluitend aan die opdrachtgever is gekoppeld.
3. Werkgever voert functie, sector, locatie, aantal mensen, uren, startdatum, taal, ploeg en eisen in.
4. Admin beoordeelt haalbaarheid en zet matching in gang.
5. Admin koppelt een geschikte werknemer en legt uurloon, factor 2,30, werkplek en contractstatus vast.
6. Pas een actieve plaatsing kan worden ingepland.

## 3. Werknemerintake en matching

1. Admin nodigt werknemer uit; het systeem maakt een intern payrollnummer aan.
2. Profiel bevat contact, woonplaats, vervoer, reisradius, ervaring, vaardigheden en beschikbaarheid.
3. Werknemer uploadt documenten naar een admin-only dossier.
4. Bevoegde medewerker controleert identiteit, arbeidsgerechtigdheid en eventueel TWV-proces volgens de dan geldende regels en het contract met de payroller.
5. Alleen na dossiercontrole wordt status “beschikbaar” of “geplaatst” gebruikt.
6. Matching weegt functie-fit, werktijden, vervoer/reistijd, taal die voor veilig werken nodig is en beschikbaarheid. Nationaliteit of vluchtelingenstatus is geen selectiekenmerk buiten noodzakelijke juridische controles.

## 4. Planning en uren

```mermaid
stateDiagram-v2
    [*] --> Gepland: werkgever/admin plant dienst
    Gepland --> Werkgever_goedgekeurd: dienst voorbij + werkgever bevestigt uren
    Werkgever_goedgekeurd --> Dubbel_goedgekeurd: werknemer accordeert
    Werkgever_goedgekeurd --> Betwist: werknemer betwist
    Betwist --> Gecorrigeerd: admin corrigeert met reden
    Gecorrigeerd --> Werkgever_goedgekeurd: werkgever keurt opnieuw goed
    Dubbel_goedgekeurd --> Geexporteerd: admin maakt payroll-export
    Geexporteerd --> [*]: regel vergrendeld
```

- De werkgever keurt eerst de geplande begin-/eindtijd en pauze goed.
- De werknemer kan pas daarna accorderen of betwisten.
- Een administratieve correctie vóór export zet beide akkoorden terug naar “te beoordelen”.
- Export selecteert alleen regels met twee akkoorden en vergrendelt ze transactioneel.
- Een wijziging ná export mag nooit stil in dezelfde regel gebeuren. Maak met de payroller een proces voor correctie-/delta-export en referentie naar de oorspronkelijke export. Dit vervolgproces is nog niet in het MVP geautomatiseerd.

## 5. Verzuim

De werkgever registreert werknemer, eerste ziektedag, verwachte operationele terugkeer en een korte niet-medische notitie. Diagnose, klachten, medicatie en behandelgegevens horen niet in dit systeem. Herstelmelding en koppeling naar een arbodienst zijn een volgende workflow.

## 6. Documenten en ondertekening

Admin bepaalt per document de zichtbaarheid: alleen admin, werkgever, werknemer of beide. Downloads lopen via een geautoriseerde applicatieroute en private bestanden staan niet onder een openbare media-URL.

De huidige knop “ondertekenen” registreert gebruiker, tijdstip, IP, user-agent en de SHA-256-hash van het bestand. Dit levert auditbewijs, maar is niet automatisch een gekwalificeerde elektronische handtekening. Koppel voor hogere bewijskracht een gespecialiseerde e-signatureleverancier.

## 7. Payroll

1. Admin kiest een periode.
2. Systeem selecteert uitsluitend dubbel geaccordeerde, nog niet vergrendelde uren.
3. CSV en Excel worden tegelijk gemaakt, gehasht en in het auditlog geregistreerd.
4. Opgenomen uren worden vergrendeld.
5. Admin downloadt en verstuurt via het afgesproken beveiligde kanaal naar de payroller.
6. Admin vergelijkt de acceptatie-/foutmelding van de payroller met regel- en urenaantal.
7. De status “verzonden/geaccepteerd” en automatische foutretour zijn nog een vervolgintegratie.
