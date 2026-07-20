# Privacy en beveiliging

## Uitgangspunt

Het platform verwerkt identiteits-, arbeids-, loon- en mogelijk verblijfsrechtelijke gegevens. Dat vraagt privacy by design, minimale toegang en aantoonbaar beheer. “Niet makkelijk te hacken” is geen eenmalige functie: het is een combinatie van code, hosting, processen, updates, monitoring en onafhankelijke controles.

## In het MVP gebouwd

- één rol per account en objectniveau-afscherming per opdrachtgever/werknemer;
- Argon2 als eerste wachtwoordhasher en minimaal 12 tekens;
- verplichte TOTP-2FA, replayblokkering, eenmalige gehashte herstelcodes;
- throttling op wachtwoord- en 2FA-pogingen;
- uitnodigingstokens alleen gehasht en met vervaldatum;
- beheerdersfuncties voor blokkeren en gecontroleerde 2FA-reset;
- CSRF-bescherming, beveiligde cookies, sessie-einde bij sluiten browser;
- HTTPS-redirect, HSTS en secure cookies zodra debug uit staat;
- clickjacking-, MIME-, referrer-, permissions- en CSP-headers;
- private documentdownloads na autorisatie, `no-store` caching en SHA-256-hash;
- belangrijke mutaties, toegang en exports in een auditlog;
- payrollregels vergrendeld na export;
- formule-injectiebescherming in CSV/Excel;
- geen medisch diagnoseveld bij ziekteverzuim;
- proxyheaders worden alleen vertrouwd als dit expliciet is ingesteld.

## Verplicht vóór livegang

1. Voer een DPIA uit met functionaris/adviseur en stel verwerkingsregister, privacyverklaring, grondslagen, bewaartermijnen en betrokkenenprocedures vast.
2. Sluit verwerkersovereenkomsten met hoster, e-mail-, opslag-, monitoring-, e-signature- en payrollleveranciers.
3. Host in een beheerde EU-omgeving met PostgreSQL, TLS, versleutelde volumes/objectopslag, dagelijkse point-in-time-back-ups en gescheiden test/productie.
4. Sla secrets in een secret manager op; gebruik een afzonderlijke veldversleutelingssleutel en plan sleutelrotatie.
5. Zet een WAF/rate limiter en gedeelde cache voor loginbeveiliging vóór de applicatie.
6. Scan uploads op malware vóór beschikbaarstelling en overweeg PDF-only of conversie naar veilig formaat.
7. Voeg centrale foutmonitoring, beveiligingsalerts en onveranderbare auditretentie toe. Log nooit wachtwoorden, tokens, 2FA-geheimen of documenten.
8. Laat dependency/scancode, penetratietest en autorisatietest uitvoeren vóór livegang en na grote wijzigingen.
9. Maak een incidentrespons- en datalekprocedure inclusief contactpersonen, triage, herstel en meldbesluit.
10. Test herstel van back-ups; een back-up die nooit is teruggezet is geen bewezen herstelplan.

## Dataminimalisatie

Bewaar alleen gegevens die nodig zijn voor matching, plaatsing, planning, contract/payout en wettelijke verplichtingen. Vermijd vrije tekst waar gestructureerde velden volstaan. Sla bij ziekte alleen operationele informatie op. Beperk kopieën van identiteits- en verblijfsdocumenten tot wat juridisch noodzakelijk is en scherm die standaard af voor opdrachtgevers.

## Voorstel bewaartermijnen

Laat onderstaande termijnen juridisch valideren en configureer daarna automatische verwijder-/anonimiseertaken:

| Gegeven | Voorstel |
|---|---|
| Niet-geplaatste kandidaat | 4 weken na einde procedure, of maximaal 1 jaar met aantoonbare toestemming |
| Planning en uren | volgens fiscale/arbeidsrechtelijke administratieplicht en payrollerafspraak |
| Contracten/loonstukken | volgens toepasselijke wettelijke plicht en claimtermijn |
| Uitnodigingen | 30 dagen na verlopen/acceptatie anonimiseren of verwijderen |
| Applicatie-auditlog | 12–24 maanden, langer alleen met gemotiveerde noodzaak |
| Verzuimnotities | zo kort mogelijk; geen medische inhoud |

## Toegangsbeheer

- Admin is een krachtige rol: houd het aantal admins klein, gebruik individuele accounts en nooit gedeelde logins.
- Controleer elk kwartaal rollen, actieve accounts en opdrachtgeverkoppelingen.
- Blokkeer vertrekkers dezelfde dag en reset 2FA alleen na verificatie via een vooraf bekend tweede kanaal.
- Gebruik aparte adminaccounts voor beheer en dagelijks werk zodra het team groeit.
- Productiedatabase, back-ups en private bestanden zijn nooit rechtstreeks bereikbaar vanaf internet.

## Juridische aandachtspunten

De externe payroller als juridisch werkgever betekent niet automatisch dat Human Potentials buiten regels voor terbeschikkingstelling, allocatie of toelating valt. Laat de constructie toetsen op onder meer WAADI/Wtta, toepasselijke cao, gelijke beloning, ketenaansprakelijkheid, vreemdelingenrecht en verantwoordelijkheden rond TWV. Het systeem bevat ondersteunende velden; een vinkje “gecontroleerd” vervangt geen deskundige dossiercontrole.
