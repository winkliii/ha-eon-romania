# E.ON Myline România — Home Assistant

🇬🇧 [Read in English](README.md)

Integrare neoficială Home Assistant pentru **E.ON Energie România** (contul Myline): cât ai
de plată, data scadenței, soldul, indexul contoarelor de gaz și curent (și la prosumatori)
și consumul pe luni. Gratuită, licență MIT, fără cheie de licență și fără perioadă de probă.

## Ce primești

Un dispozitiv pe fiecare contract (codul de încasare). La un contract DUO (gaz + curent)
senzorii de contor apar o dată pentru gaz și o dată pentru curent.

| Entitate | Ce arată |
|---|---|
| `Total de plată` (RON) | suma facturilor neachitate; facturile sunt în atributul `invoices` |
| `Facturi neachitate` | câte facturi mai au ceva de plată |
| `Data scadenței` / `Zile până la scadență` | cea mai apropiată scadență (zile negative = restanță) |
| `Factură restantă` (binar) | pornit când o factură neachitată a trecut de scadență |
| `Sold` / `Sold prosumator` (RON) | soldul din Myline (cel de prosumator doar dacă ești prosumator) |
| `Ultima plată` (RON) / `Data ultimei plăți` | cea mai nouă plată; ultimele 24 de plăți și `paid_this_year` (plătit anul ăsta) în atribute |
| `Preț gaz` / `Preț curent` (RON/kWh, cu TVA) | prețul contractual pe kWh, cu TVA — doar unde îl trimite E.ON; fără TVA și componentele (furnizare, distribuție, transport) în atribute. Îl poți pune ca preț al rețelei în panoul Energie. |
| `Index contor` (m³ / kWh) | ultimul index al fiecărui contor, `total_increasing` — merge în panoul Energie; citirile vechi (luna, valoarea, cine a citit) în atributul `readings` |
| `Index energie livrată` (kWh) | prosumatori: energia dată în rețea |
| `Consum ultima lună` | ultima lună facturată, istoricul pe 24 de luni în atribute |
| `Perioadă de autocitire` (binar) | pornit cât E.ON primește autocitirea; începutul / sfârșitul în atribute |
| `Probleme la actualizare` (diagnostic, oprit) | ce cerere a eșuat la ultima actualizare |

### Istoricul în panoul Energie

Home Assistant ține doar ce arată un senzor din ziua în care există. Integrarea scrie și
istoricul pe care îl păstrează E.ON în statisticile pe termen lung ale HA, deci trecutul apare
în panoul Energie și în graficele de statistici:

* `eon_myline:<contract>_consumption` — consumul facturat pe fiecare lună (24 de luni, m³ sau kWh);
* `eon_myline:<contract>_<contor>_returned` — prosumatori: energia dată în rețea, din citirile lunare.

Le adaugi din **Setări → Tablouri de bord → Energie** (consum gaz, consum din rețea, energie
dată în rețea). E.ON știe doar luni întregi, așa că fiecare lună e pusă la prima ei oră.

## Cardul pentru tabloul de bord

Integrarea vine cu cardul ei, `custom:eon-myline-card` — nu trebuie adăugat ca resursă, se încarcă singur.
Își găsește singur entitățile integrării, oricum s-ar numi.

```yaml
type: custom:eon-myline-card        # tot: plăți, gaz, curent
```

```yaml
type: custom:eon-myline-card
part: payments                      # sau: gas, electricity — câte un card pe secțiune
contract: "002100000000"            # opțional: care contract, dacă ai mai multe
language: ro                        # opțional: ro sau en (implicit: limba din Home Assistant)
```

* **Plăți** — suma de plată mare, o etichetă cu scadența (albastru, portocaliu cu 5 zile înainte, roșu la
  restanță, verde când n-ai nimic de plată), soldul de prosumator, ultima plată, plătit anul acesta, ultimele plăți.
* **Gaz / Curent** — consumul facturat pe luni ca bare (o culoare pe an); atingi o bară și vezi luna și
  diferența față de aceeași lună de anul trecut. Indexul contorului cu ultima citire și cine a citit, indexul
  de energie livrată la prosumatori, perioada de autocitire, media lunară.

Textele urmează limba din Home Assistant (română sau engleză).

## Instalare

HACS → ⋮ → *Custom repositories* → `https://github.com/winkliii/ha-eon-romania`,
categoria *Integration* → instalează **E.ON Myline România** → repornește Home Assistant.

Apoi *Setări → Dispozitive și servicii → Adaugă integrare → E.ON Myline România* și scrie
e-mailul și parola contului Myline. Dacă ai verificarea în doi pași, pasul următor cere codul
trimis de E.ON. Alegi contractele (implicit toate). Intervalul de citire (implicit 6 h,
1–24 h) e în opțiunile integrării.

E-mailul și parola stau doar în Home Assistant și se trimit doar către E.ON.

## Cum rămâne sesiunea deschisă

* Tokenul de acces ține cam o oră. Se reînnoiește cu 5 minute înainte să expire, cu
  tokenul de reîmprospătare (fluxul aplicației) sau cu reîmprospătarea din site.
* Fiecare token nou se salvează în integrare, deci după o repornire a Home Assistant sesiunea
  continuă din tokenul salvat — fără autentificare nouă și fără cod 2FA nou.
* Dacă E.ON refuză reîmprospătarea și contul **nu** are 2FA, integrarea se autentifică singură
  din nou cu parola salvată.
* Dacă contul **are** 2FA, codul nu se poate scrie în fundal: Home Assistant arată cardul
  *Reautentificare* (parola, apoi codul). Integrarea nu încearcă autentificări repetate în
  fundal, deci nu primești zeci de coduri pe e-mail.
* La erori de server (timp depășit, 429, 5xx) cererea se reîncearcă de 3 ori; dacă pică o
  singură cerere, valoarea ei veche rămâne și celelalte se actualizează.

## De știut

* Neoficială: E.ON își poate schimba API-ul oricând.
* Adresa API-ului, cheile de abonament și semnătura de la autentificare sunt cele ale
  aplicației Myline și ale paginii web publice.
* Diagnosticul (*Descarcă diagnosticul*) scoate parolele, tokenurile, numele și adresele.

Licență MIT.
