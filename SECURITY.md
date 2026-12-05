# Bezpieczeństwo

[English below](#english)

## Zgłaszanie podatności

Podatności zgłaszaj e-mailem na **kontakt@vaglio.one**, w temacie wpisz „Bezpieczeństwo”. Nie zgłaszaj ich w publicznych
zgłoszeniach (Issues), dyskusjach ani w mediach społecznościowych, dopóki nie wydamy poprawki.

W zgłoszeniu podaj:

- czego dotyczy podatność (moduł, adres API, plik) i w jakiej wersji kodu (commit z gałęzi `main`);
- kroki pozwalające ją odtworzyć i jej możliwe skutki;
- czy i jak możemy się z Tobą skontaktować oraz czy chcesz zostać wymieniony w opisie poprawki.

Potwierdzimy otrzymanie zgłoszenia, ocenimy je i poinformujemy Cię o ustaleniach oraz o wydaniu poprawki.

## Zakres

- Kod z tego repozytorium, w najnowszej wersji gałęzi `main`. Starszych wersji nie poprawiamy osobno.
- Usługa VAGLIO prowadzona przez meet4bit Sp. z o.o. (`vaglio.one`, `app.vaglio.one`).

Instalacje VAGLIO prowadzone przez inne podmioty nie są usługą meet4bit: problem z taką instalacją zgłoś jej operatorowi.
Podatność w samym kodzie zgłoś także nam.

## Zasady testowania

- Testuj na własnej instalacji lokalnej (`./start.sh`, opis w [README](README.md)), a nie na `app.vaglio.one`.
- Nie uzyskuj dostępu do danych innych osób ani organizacji, nie zmieniaj ich i nie usuwaj.
- Nie przeprowadzaj ataków odmowy usługi, socjotechniki ani testów fizycznych.

Nie będziemy dochodzić roszczeń wobec osób, które w dobrej wierze szukają podatności zgodnie z tymi zasadami i zgłaszają je
nam jako pierwszym.

---

<a id="english"></a>

## Security (English)

### Reporting a vulnerability

Report vulnerabilities by e-mail to **kontakt@vaglio.one** with "Security" in the subject line. Please do not report them in
public issues, discussions or social media until a fix has been released.

Include what is affected (module, API path, file) and the code version (commit on `main`), steps to reproduce and the possible
impact, and whether you would like to be credited. We will acknowledge your report, assess it and keep you informed about our
findings and the fix.

### Scope

The code in this repository (latest `main` only) and the VAGLIO service operated by meet4bit Sp. z o.o. (`vaglio.one`,
`app.vaglio.one`). VAGLIO instances run by others are not a meet4bit service: report issues with such an instance to its
operator, and report vulnerabilities in the code itself to us as well.

### Testing rules

Test on your own local installation (`./start.sh`, see the [README](README.md)), not on `app.vaglio.one`. Do not access,
modify or delete other people's or organisations' data, and do not run denial-of-service, social engineering or physical
tests. We will not pursue claims against anyone who researches in good faith under these rules and reports to us first.
