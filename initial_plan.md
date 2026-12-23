# Thin Book Market Making : plan initial

Écrit le 22/12/2026 au soir, avant tout téléchargement de carnet ou de transactions. Vérifié auparavant : existence et taille
des fichiers, grille de frais de la bourse, conditions d'usage du fournisseur. Ces critères sont figés ; toute déviation est
datée dans CHANGELOG.md.

## Question
Sur un marché où passent quelques centaines d'ordres par jour, que gagne un teneur de marché une fois retirées la sélection
adverse et le stock, et combien vaut le décalage des prix selon le stock (inventory skew) ?

## Hypothèse et mécanisme
- H1 (skew). Décaler les deux prix contre le stock attire le flux qui le réduit. La dispersion du P&L quotidien baisse nettement,
  pour un coût faible en spread capté.
- H2 (économie). Le spread affiché sur un marché mince dépasse la sélection adverse moyenne : une cotation passive sans frais gagne.
- H3 (frais). Ce gain couvre la commission maker du premier palier.
- Hypothèse nulle : même dispersion avec ou sans skew ; P&L moyen sans frais nul ou négatif (spread = coût de l'information).

## Critères de kill (hors échantillon, 5 paires minces, file de base)
- K1 skew : le skew choisi réduit l'écart type du P&L quotidien d'au moins 25 % face à la cotation symétrique de même
  demi-spread, borne haute de l'intervalle à 95 % du ratio sous 1, et le coût en P&L moyen reste sous 10 % du spread capté brut
  de la cotation symétrique.
- K2 économie sous mandat (sans frais) : P&L moyen par paire et par jour de la cotation avec skew > 0, borne basse à 95 % > 0.
- K3 économie au premier palier : même mesure, nette de la commission maker de 0,40 % (et taker 0,80 % à la liquidation) > 0.
- Verdict : GO si K1, K2 et K3 ; CONDITIONNEL si K1 et K2 seulement ; KILL sinon. Le résultat du skew (K1) est toujours donné à part.

## Données
- Tardis.dev, Kraken, `incremental_book_L2` et `trades`, premier jour de chaque mois (accès libre). Un jour = 24 h UTC.
- Jours de sélection et d'amorçage : 01/10, 01/11 et 01/12/2024. Apprentissage : 12 jours, janvier à décembre 2025.
  Test : 12 jours, janvier à décembre 2026. Le test est lancé une seule fois par configuration retenue, après le choix.
- Conditions du fournisseur : résultats dérivés publiables en graphiques et statistiques avec citation, aucune redistribution de
  lignes brutes. `data/` reste local ; la page contient des images et des séries agrégées.

## Univers (règle fixée avant de voir les données)
1. Paires au comptant cotées en EUR, carnet disponible du 01/10/2024 au 01/12/2026. Exclus : BTC, ETH, stablecoins, monnaies
   fiduciaires, or tokenisé, actions tokenisées.
2. Ordres agressifs par jour = transactions de même horodatage et même sens regroupées. Moyenne géométrique sur les trois jours de
   sélection comprise entre 150 et 800.
3. Classement par proximité (en log) à 300 ordres par jour ; dans cet ordre, on retient une paire si son spread médian du 01/12/2024
   vaut au moins 3 pas de cotation et au moins 5 pb. On s'arrête à 5 paires.
4. Témoin liquide : ETH-EUR, mesuré à part, exclu des critères.
Une paire dont l'activité change ensuite reste dans l'étude.

## Moteur de rejeu
- Reconstruction L2 au niveau du prix ; remise à zéro à chaque snapshot ; carnet lu seulement à la fin d'un message complet ;
  message croisé compté et cotation suspendue tant que le carnet est croisé ; trou de plus de 60 s sans message compté.
- Nos ordres arrivent derniers de leur file : quantité devant nous = quantité affichée à l'arrivée.
- Avancée : les transactions à notre prix consomment d'abord la file. Annulations : base au prorata (la part devant nous) ;
  pessimiste, toutes derrière ; optimiste, toutes devant.
- Exécution si une transaction traverse notre prix, si elle épuise la file à notre prix, ou si le meilleur prix opposé atteint le nôtre.
  Volume limité à celui réellement traité.
- Latence de 200 ms entre l'observation et l'effet au carnet, annulation comprise : l'ancien prix reste exposé entre-temps.
  Sensibilité à 50 ms et 1 s. Au plus une modification par seconde et par côté.
- Post-only : un prix qui croiserait est ramené à un pas du meilleur opposé. On remplace un ordre quand la cible s'écarte du prix
  en place de plus d'un quart du demi-spread de référence, afin de garder la file.
- Lot commun : médiane, sur les 5 paires, du montant moyen d'un ordre agressif aux jours de sélection, arrondie à 100 EUR.
  Stock limité à 10 lots : au plafond, le côté qui l'augmente disparaît.
- Cotation de 00:05 à 23:55 UTC, puis liquidation en traversant le carnet réel sur plusieurs niveaux.
- Nos ordres n'ont pas d'impact : le marché rejoué ne réagit pas à notre présence.

## Stratégies (27 variantes)
h = demi-spread de référence, moyenne exponentielle causale du demi-spread affiché (demi-vie 10 min).
- Symétrique : juste valeur +/- m.h, m dans {0,75 ; 1 ; 1,5}.
- Skew linéaire : centre = juste valeur - k.h.(stock / limite), k dans {0 ; 0,5 ; 1 ; 2}. k = 0 est la cotation symétrique.
- Juste valeur : mid ou microprice de Stoikov (2018) estimé sur les trois jours disponibles précédents. Total 3 x 4 x 2 = 24.
- Guéant-Lehalle-Fernandez-Tapia, forme asymptotique, sigma, A et k estimés sur les trois jours précédents, aversion
  gamma = c.k avec c dans {0,05 ; 0,2 ; 1} : 3 variantes.

## Choix sur l'apprentissage (sans frais, file de base, 5 paires réunies)
- m* : meilleur P&L moyen en symétrique autour du mid.
- k* : à m*, plus faible écart type parmi les k dont le coût moyen reste sous 10 % du spread capté du symétrique.
- c* : même règle pour GLFT (à défaut, plus faible écart type).
- Microprice : même m* et k*, seule la juste valeur change.

## Mesures
P&L = spread capté (face au mid juste avant l'exécution) + sélection adverse (mouvement du mid sur 5 min après l'exécution)
+ stock (le reste de la valorisation) - liquidation - frais. Markouts à 1 s, 10 s, 1 min, 5 min ; fill rate ; temps de présence
des deux côtés ; demi-vie du stock (autocorrélation à 1 min) ; écart type du P&L quotidien, centré par paire.
Commission d'équilibre : P&L sans frais / montant traité, en pb.

## Inférence
Bootstrap à deux étages (jours, puis paires), 10 000 tirages, appariement conservé entre stratégies. Puissance : 60 paires-jours,
12 jours indépendants, 5 paires corrélées. Seuls des effets larges sont détectables.

## Contrôle de Glosten-Milgrom
Sur tous les ordres agressifs du marché : p = part nette d'ordres suivis à 5 min d'un mouvement supérieur au demi-spread payé
(moins la part symétrique de sens opposé, due au bruit), J = ampleur moyenne de ces mouvements, p x J comparé au demi-spread observé.

## Biais surveillés
- Lookahead : paramètres sur jours passés, décisions sur l'état observé, latence ; l'appariement transactions et baisses de niveau
  sert seulement à la comptabilité de la file.
- Survie : la règle demande une paire encore cotée en décembre 2026. Biais déclaré.
- Sélection : règle d'univers et critères écrits avant ; 27 variantes déclarées.
- Coûts : grille actuelle appliquée à tous les jours. Régimes : 12 mois distincts, résultats donnés par mois.
- Calendrier : seuls des premiers du mois, parfois fériés (1er janvier, 1er mai). Rien ne garantit qu'ils représentent les autres jours.

## Livrables
Page interactive, clip carré, poster, README, brief. Tests : reconstruction, file d'attente, exécution, comptabilité, GLFT.
