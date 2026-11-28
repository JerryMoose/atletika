ATLETIKA – počasí a závody (web + PWA + Android)

SLOŽKY
  site/       hotová stránka (index.html + live.js = stahování v zařízení), PWA (manifest, sw.js, icons/), data/races.json (generuje se)
  data/       paměť propozic (propozice_cache2.json) a ručně ověřené závody (overrides.json)
  atletika_tool.py   stáhne kalendář + propozice a zapíše site/data/races.json
  server.py   web server + aktualizace každé 2 h + admin API
  android/    projekt Android aplikace (obal kolem webu)
  github-workflows/  automatika pro GitHub (hosting zdarma a sestavení APK) – zkopíruj obě
              yml do .github/workflows/ (já tam z bezpečnostních důvodů zapisovat nemohu)

1) SPUŠTĚNÍ NA PC (Docker)
  Nainstaluj Docker Desktop, v této složce spusť:   docker compose up -d --build
  Otevři http://localhost:8080  (data se stáhnou do pár minut, stránka je hned použitelná
  díky vestavěné kopii). Logy: docker compose logs -f   Zastavit: docker compose down
  Z telefonu ve stejné Wi-Fi: http://<IP-počítače>:8080

2) ADMIN (ladění)
  Jen na PC (myš, okno aspoň 900 px) – vlevo dole je sotva viditelné ⚙.
  Přihlášení: admin / admin (změna: ADMIN_USER / ADMIN_PASS v docker-compose.yml).
  Panel ukazuje stav dat, počasí, závody bez polohy, chyby; umí vynutit stažení,
  vymazat cache a ručně upravit tagy závodu (uloží se v prohlížeči; tlačítko "Zkopírovat
  ruční úpravy" vyrobí JSON pro data/overrides.json, aby platily všude).
  POZOR: admin/admin je jen pohodlí pro ladění. Před zveřejněním na internetu heslo změň.

3) WEB ZDARMA (GitHub Pages)
  Nahraj celou složku na GitHub (repozitář veřejný nebo s Pages), Settings -> Pages -> Source:
  GitHub Actions. Workflow "update" stáhne data každé 2 h a nasadí site/.
  Volitelně proměnná CAL_URL (Settings -> Variables), jinak se použije výchozí kalendář.

4) TELEFON – INSTALACE Z PROHLÍŽEČE (hned, bez APK)
  Otevři adresu webu v Chrome na Androidu -> menu ⋮ -> "Přidat na plochu" / "Nainstalovat aplikaci".
  Ikona se chová jako aplikace, při každém otevření si stáhne čerstvá data, funguje i offline.

5) ANDROID APK (bez serveru – vše se děje v telefonu)
  APK nejde sestavit bez Android SDK, proto ho sestaví GitHub zdarma:
  Actions -> "android" -> Run workflow. Po pár minutách je soubor atletika.apk v Releases ("latest")
  – stáhni ho v telefonu a nainstaluj (povol instalaci z neznámých zdrojů).
  Stránka je vestavěná přímo v APK. Při otevření si aplikace sama stáhne z internetu:
    * kalendář závodů na 62 dní + propozice (disciplíny a kategorie) z online.atletika.cz,
    * počasí z yr.no (MET Norway),
    * v záložce Kluby seznam oddílů a výsledky vybraného dne.
  Stahuje se přes nativní most (soubor live.js + MainActivity.java), takže nepotřebuješ žádný server,
  ani Docker, ani GitHub Pages. Bez internetu ukáže poslední uložená data. Obnova každé 2 h při používání.
  Co se ukládá v telefonu: jen paměť propozic budoucích závodů (maže se po proběhnutí) a poslední
  seznam závodů (proběhlé se při načtení vyhazují). Výsledky dne se neukládají vůbec, drží se jen v paměti.

6) ZÁLOŽKA KLUBY
  Kraj + hledání oddílu (379 oddílů z adresáře svazu) -> vybereš den (dnes a 13 dní zpět) ->
  ukáže výsledky atletů vybraného oddílu ze všech závodů toho dne, u kterých jsou výsledky zveřejněné.
  Vybraný oddíl si aplikace pamatuje. V prohlížeči na PC záložka funguje přes server (Docker),
  na GitHub Pages ne (web svazu nepovoluje přímé dotazy z cizí stránky).

JAK SE ČTOU PROPOZICE
  Z části "Soutěže" propozic se přečtou disciplíny a kategorie (✓ z propozic). Když část chybí,
  tagy jsou jen odhad (~) a zobrazí se při filtru "Neurčené závody: Ukázat". Štítek
  "klubový / oddílový závod?" je jen upozornění, závod se neskrývá.
  Chybné tagy oprav v adminu a ulož do data/overrides.json (mají vždy přednost).
