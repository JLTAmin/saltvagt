# Saltvagt

Tidsserier for saltvand, der løber fra Skagerrak ind i Kattegat og videre gennem Storebælt, Lillebælt og Øresund. Døgn- og månedsværdier fra 1993 til i dag, plus prognose. GitHub kører opdateringen hver dag, og appen åbnes i telefonens browser.

## Kom i gang

1. Opret en gratis konto på https://data.marine.copernicus.eu.
2. Opret et offentligt GitHub-repo, og læg alle filerne her i det på grenen `main`, også mappen `.github`.
3. Gå til Settings > Secrets and variables > Actions, og opret `COPERNICUS_USERNAME` og `COPERNICUS_PASSWORD`.
4. Gå til Settings > Pages, vælg "Deploy from a branch", `main` og mappen `/docs`.
5. Gå til Actions > Opdater saltdata > Run workflow. Første kørsel henter hele historikken. Stopper den undervejs, så start den igen. Den fortsætter, hvor den slap.
6. Åbn `https://<brugernavn>.github.io/<repo>/` på telefonen, og vælg "Føj til hjemmeskærm".

Repoet og data er offentlige. Adgangskoden ligger krypteret som en secret og vises ikke.

## Sådan beregnes tallene

- Fire øst-vest-tværsnit (`SECTIONS` i `saltvagt.py`): Skagen-Göteborg 57,70° N, Storebælt 55,34° N, Lillebælt 55,33° N og Øresund 55,80° N.
- Vandtransport = strøm mod syd × lagtykkelse × cellebredde. Salttransport = vandtransport × massefylde × saltholdighed.
- `salt_in` og `water_in` er summen af de celler, hvor vandet løber mod syd. `salt_net` og `water_net` er ind minus ud.
- Enheder: mio. ton salt pr. døgn og km³ vand pr. døgn. Månedsværdier er gennemsnit pr. døgn.
- Reanalysen bruges, så langt den rækker. Derefter bruges analysen, og fra i dag prognosen (`kind` i døgnfilerne).

## Forbehold

- Det er modeltal. Modellen har celler på ca. 1 sømil, så Lillebælt og Øresund er kun få celler brede ved tværsnittene.
- Beregningen bruger døgnmidler. Bevægelser inden for døgnet, fx tidevand, er ikke med.
- Hvirvler ved Skagen kan føre det samme vand ind og ud igen. Det øger `salt_in`, men ikke `salt_net`.
- Lagtykkelsen er tilnærmet ud fra dybdeniveauerne, og det nederste lag er ikke tilpasset havbunden præcist.

Data: E.U. Copernicus Marine Service Information, https://doi.org/10.48670/moi-00013 og https://doi.org/10.48670/moi-00010.

Test: `python -m pytest`
