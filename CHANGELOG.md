# CHANGELOG

- 2026-12-22 22h50 : plan initial écrit et figé avant téléchargement (initial_plan.md).
- 2026-12-22 22h58 : essai du moteur sur deux paires-jours d'apprentissage (KSM-EUR et INJ-EUR, 01/01/2025). Constats et décisions,
  prises avant le calcul de la grille et avant tout regard sur 2026 :
  1. Le spread capté face au mid juste avant l'exécution est proche de zéro ou négatif : une bonne part des exécutions arrive quand le
     mid a déjà bougé vers nous (prix périmé, latence de 200 ms et une modification par seconde). Le P&L est donc décomposé un cran
     plus finement : marge prévue à la décision (edge) + dérive avant l'exécution (stale) = spread capté. Le plafond de coût du critère
     K1 (10 % du « spread capté brut ») est rapporté à la marge prévue, seule grandeur positive par construction. Seuils inchangés.
  2. Plus de la moitié des exécutions vient de la règle « le meilleur prix opposé atteint le nôtre ». C'est la convention usuelle des
     moteurs de rejeu et elle reste la base. En réalité une partie de ces ordres serait post-only et reculerait : une sensibilité sans
     cette règle est ajoutée (exécution par transactions réelles seulement).
  3. Demi-spreads plus larges ajoutés, m dans {2 ; 3}, autour du mid, pour les quatre skews : 8 variantes. Total déclaré : 35.
- 2026-12-22 23h06 : apprentissage 2025 calculé sous les deux règles d'exécution (35 variantes x 2). Test 2026 encore fermé.
  1. Règle « book » (figée) : les 35 variantes perdent de l'argent même sans frais. Près du meilleur prix, elle fait traiter
     au rejeu une part irréaliste du volume réellement imprimé par le marché : 1,6 fois ce volume à m = 0,75, 0,8 à 1,2 fois à m = 1,
     0,14 fois à m = 3. Elle compte comme exécution chaque ordre passif concurrent qui atteint notre prix.
  2. Règle « prints » (exécution par transactions réelles uniquement) : P&L moyen indiscernable de zéro sans frais.
  3. Décision, avant l'ouverture du test : les critères K1 à K3 sont évalués sous les deux règles, chacune avec les paramètres
     choisis sous sa propre règle, et les deux verdicts sont publiés. « book » est la borne basse, « prints » la borne haute de
     réalisme retenue pour les graphiques, car chaque exécution y correspond à une transaction réellement imprimée.
  4. Le plan ne disait pas quoi faire si aucun k ne respecte le plafond de coût. Même repli que pour GLFT : plus faible écart type.
  5. Échelle m = 1 (cotation au demi-spread habituel) calculée en plus sur le test, à titre descriptif, hors critères.
- 2026-12-22 23h20 : test 2026 ouvert une fois, configurations retenues. Verdict KILL sous les deux règles (K2 et K3 échouent ; K1 passe sous
  « prints », échoue sous « book » par son intervalle). Ajouts postérieurs à l'ouverture, donc exploratoires et présentés comme tels,
  sans effet sur le verdict :
  1. Robustesse de K1 : une seule paire-jour (APE-EUR, 01/05/2026) pèse lourd dans l'écart type. Ratio recalculé en retirant chaque
     paire-jour à tour de rôle, et en écart absolu moyen.
  2. k* est au bord de la grille (k = 2). Échelle prolongée à k dans {4 ; 8 ; 16} à m* sous « prints », sur 2025 et 2026, pour voir où le
     skew cesse de servir. Ces trois points s'ajoutent aux 35 variantes déclarées.
- 2026-12-22 23h40 : page, clip et poster produits. La journée montrée (APE-EUR, 01/05/2026) est la pire des 60 paires-jours de test pour les prix fixes ; la page le dit. Contrôles ajoutés (analysis/checks.py) : causalité, volume imprimé, markouts recalculés.
