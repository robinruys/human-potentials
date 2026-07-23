# Privacy, beveiliging en compliance

## Belangrijke grens

Het portaal is gebouwd volgens privacy-by-designprincipes, maar software kan een organisatie niet zelfstandig “AVG-proof” of arbeidsrechtelijk compliant maken. Human Potentials en de externe payroller moeten vóór livegang contractueel vastleggen wie juridisch werkgever, verwerkingsverantwoordelijke, verwerker en ontvanger is per gegevensstroom. Laat dit document, de DPIA en de contracten toetsen door een privacy- en arbeidsrechtadviseur.

## Technisch ingebouwd

- vier afgeschermde rollen met controle op rol én objectniveau;
- werkgevers zien alleen werkrelevante gegevens van eigen geplaatste flexwerkers;
- W-documenten en kandidaatdossiers zijn alleen toegankelijk voor admin en intercedent;
- BSN en IBAN worden veldversleuteld opgeslagen en alleen gemaskeerd getoond;
- Argon2, minimaal 12 tekens en verplichte TOTP-2FA met replayblokkering en gehashte herstelcodes;
- eenmalige, gehashte uitnodigingstokens met vervaldatum;
- throttling op wachtwoord- en 2FA-pogingen;
- CSRF-bescherming, veilige sessies, CSP, HSTS/HTTPS in productie en `no-store` op portalschermen;
- private documentdownloads na autorisatie, SHA-256-bestandshash en auditregistratie;
- auditlog voor gevoelige dossierinzage, mutaties, goedkeuringen en exports;
- payrollregels worden na export transactioneel vergrendeld;
- bescherming tegen formule-injectie in CSV en Excel;
- geen veld voor diagnose of andere medische informatie bij verzuim of verlof.

## Dataminimalisatie per fase

| Kandidatenfase | Nodig | Nog niet verzamelen |
|---|---|---|
| Nieuw / intake | naam, contact, woonplaats, bereikbaarheid, ervaring, beschikbaarheid en reisafstand | BSN, IBAN en volledige ID-kopie zonder vastgestelde noodzaak |
| Dossiercontrole | geboortegegevens, nationaliteit, arbeidsgerechtigdheid, relevante documentgegevens en verloopdatum | gegevens die niet nodig zijn voor de controle |
| Plaatsing / indiensttreding | BSN en vereiste identiteits-/verblijfsdocumenten volgens de rolverdeling met de payroller | kopieën delen met opdrachtgever tenzij een concrete wettelijke plicht geldt |
| Voor verloning | IBAN en payrollgegevens | betaalgegevens van kandidaten die niet worden verloond |
| Einde relatie | alleen wettelijke administratie en onderbouwde claimdossiers | overige kandidaat- en vrije notities |

De huidige invoervelden ondersteunen al deze fasen. Het interne werkproces bepaalt wanneer de velden werkelijk mogen worden gevuld. De intercedent mag BSN en IBAN dus niet standaard tijdens de eerste intake opvragen.

## Identiteits- en W-documenten

De juridisch werkgever controleert bij indiensttreding het originele geldige identiteitsbewijs en heeft een wettelijke bewaarplicht. Een inlener controleert eveneens het origineel, maar mag bij een reguliere uitzendkracht niet zonder meer een kopie bewaren. Voor werknemers van buiten de EER en bij werkvergunningen gelden aanvullende plichten. Daarom:

1. leg met de payroller vast wie het originele document controleert en de wettelijke kopie bewaart;
2. registreer in Human Potentials wie, wanneer en op welke grondslag de controle deed;
3. geef opdrachtgevers nooit toegang tot het centrale W-documentdossier;
4. verstrek een kopie alleen na gedocumenteerde juridische controle van de specifieke situatie;
5. gebruik een aparte bewaartermijn en een periodieke review op verlopen documenten.

## Bewaarbeleid dat nog moet worden vastgesteld

| Gegeven | Werkvoorstel, juridisch valideren |
|---|---|
| Afgewezen/niet-geplaatste kandidaat | verwijderen binnen 4 weken na einde procedure; maximaal 1 jaar met geldige toestemming voor portefeuille |
| BSN/IBAN kandidaat zonder plaatsing | niet verzamelen; indien onterecht ontvangen direct verwijderen |
| Identiteitskopie werknemer | wettelijke termijn bij de partij die als werkgever bewaarplichtig is |
| Planning, uren, contracten en loonstukken | termijn per fiscale, loon- en arbeidsrechtelijke plicht van payroller/Human Potentials |
| CRM-notities | doelgebonden termijn; periodiek opschonen en geen gevoelige vrije tekst |
| Verzuim-/verlofnotities | zo kort mogelijk, uitsluitend operationeel en nooit medisch |
| Auditlog | voorstel 24 maanden; langer alleen met aantoonbare noodzaak |

Maak automatische anonimiseer- en verwijdertaken voordat de productieomgeving persoonsgegevens ontvangt. Het veld `retention_review_at` ondersteunt controle, maar verwijdert nog niet automatisch.

## Verplicht vóór productie

1. DPIA, verwerkingsregister, privacyverklaring, grondslagen, bewaarbeleid en processen voor inzage/verwijdering/correctie vaststellen.
2. Verwerkers- en gegevensdelingsovereenkomsten sluiten met payroller, hoster, e-mail, opslag, monitoring en e-signing.
3. Productie hosten in een beheerde EU-omgeving met PostgreSQL, versleutelde private objectopslag, TLS en herstelbaar geteste back-ups.
4. Secrets buiten GitHub in een secret manager bewaren; aparte productie-, acceptatie- en veldversleutelingssleutels gebruiken en sleutelrotatie inrichten.
5. Uploads vóór beschikbaarstelling op malware scannen en toegestane bestandstypen verder beperken.
6. Gedeelde rate limiting/WAF, foutmonitoring, beveiligingsalerts en onveranderbare auditretentie toevoegen.
7. Dependency-, code-, autorisatie- en penetratietest uitvoeren vóór livegang en na grote releases.
8. Incidentrespons, datalekprocedure, continuïteitsplan en formele account-offboarding oefenen.
9. Elk kwartaal rollen, actieve accounts, dossierinzage en opdrachtgeverkoppelingen beoordelen.
10. Productiegegevens nooit naar acceptatie kopiëren; gebruik synthetische testdata.

## Wtta en arbeidsrechtelijke voorbereiding

Per 1 juli 2026 is het eerste implementatiedeel van de Wet toelating terbeschikkingstelling van arbeidskrachten (Wtta) in werking. Het toelatingsstelsel en diverse administratieplichten volgen op 1 januari 2027; het uit- en inleenverbod zonder toelating en de handhaving volgen volgens het gepubliceerde besluit op 1 januari 2028. Laat direct beoordelen of Human Potentials, de payroller of beide als uitlener kwalificeren en wie de aanvraag-, administratie-, informatie- en normenkaderverplichtingen draagt.

## Primaire bronnen, gecontroleerd 22 juli 2026

- [Rijksoverheid – identificatieplicht voor werkgevers en inleners](https://www.rijksoverheid.nl/vraag-en-antwoord/identificatieplicht/wat-moet-ik-als-werkgever-doen-om-te-voldoen-aan-de-identificatieplicht)
- [Rijksoverheid – vergunningen voor buitenlandse werknemers](https://www.rijksoverheid.nl/themas/migratie-en-reizen/buitenlandse-werknemers/vergunningen-buitenlandse-werknemers)
- [Autoriteit Persoonsgegevens – AVG bij het aannemen van de eerste werknemer](https://www.autoriteitpersoonsgegevens.nl/uploads/imported/mkb_eerste_medewerker.pdf)
- [Staatsblad 2026, 159 – gefaseerde inwerkingtreding Wtta](https://zoek.officielebekendmakingen.nl/stb-2026-159.html)
