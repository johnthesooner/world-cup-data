# 2026 FIFA World Cup — Forecast

Simulated by `worldcup forecast` using a Poisson/Dixon-Coles model fitted on
the last 8 World Cup finals (1994–2022). 5,000 Monte Carlo runs, each
simulating all 72 group-stage matches and a seeded 32-team knockout bracket.

**How to read this:** *champion_pct* is the fraction of simulations in which
that team won the tournament. The probabilities are model outputs, not
official odds. See methodology notes at the bottom.

*Tournament start: 11 June 2026 · Final: 19 July 2026 · MetLife Stadium, NJ*


## Championship probabilities

![Championship probabilities](../charts/wc2026_championship_probs.png)

| team | group | group_advance_pct | r16_pct | qf_pct | sf_pct | final_pct | champion_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Netherlands | F | 94.5% | 69.9% | 46.0% | 29.7% | 18.6% | 11.5% |
| Colombia | K | 98.9% | 70.9% | 43.3% | 29.5% | 18.3% | 11.0% |
| Germany | E | 97.3% | 71.9% | 46.7% | 30.1% | 18.3% | 10.5% |
| France | I | 98.5% | 62.8% | 38.9% | 27.6% | 17.3% | 9.5% |
| Spain | H | 98.8% | 69.8% | 39.9% | 24.8% | 14.0% | 7.2% |
| Belgium | G | 97.2% | 67.4% | 37.0% | 21.1% | 10.8% | 5.6% |
| Brazil | C | 97.2% | 64.2% | 42.4% | 20.5% | 10.1% | 5.4% |
| England | L | 98.7% | 57.2% | 31.9% | 19.4% | 10.3% | 4.9% |
| Argentina | J | 96.7% | 50.8% | 27.9% | 16.2% | 7.7% | 4.1% |
| Sweden | F | 82.0% | 50.2% | 30.0% | 15.8% | 7.6% | 3.6% |
| New Zealand | G | 89.9% | 54.0% | 27.4% | 13.5% | 6.5% | 3.1% |
| Uruguay | H | 93.0% | 56.5% | 29.2% | 14.6% | 6.4% | 3.0% |
| Portugal | K | 96.0% | 53.8% | 28.1% | 14.5% | 6.9% | 3.0% |
| Croatia | L | 97.5% | 50.8% | 25.3% | 14.7% | 6.8% | 2.8% |
| Paraguay | D | 78.5% | 44.6% | 24.2% | 10.6% | 5.0% | 2.3% |
| Türkiye | D | 81.2% | 46.7% | 25.7% | 10.9% | 5.0% | 2.1% |
| Morocco | C | 88.1% | 44.9% | 24.7% | 10.8% | 4.6% | 2.0% |
| Ecuador | E | 79.1% | 40.5% | 20.8% | 7.9% | 3.4% | 1.4% |
| Norway | I | 78.5% | 33.1% | 13.5% | 6.3% | 2.4% | 0.9% |
| Japan | F | 61.3% | 30.8% | 14.3% | 5.6% | 2.1% | 0.8% |
| Algeria | J | 81.2% | 29.2% | 11.7% | 5.1% | 2.0% | 0.7% |
| Bosnia and Herzegovina | B | 94.3% | 47.9% | 18.2% | 6.0% | 1.9% | 0.7% |
| Mexico | A | 79.2% | 39.5% | 18.0% | 6.2% | 2.3% | 0.6% |
| Senegal | I | 71.3% | 26.0% | 9.3% | 3.8% | 1.3% | 0.5% |
| Côte d'Ivoire | E | 71.4% | 32.1% | 13.9% | 4.8% | 1.6% | 0.4% |
| Ghana | L | 87.1% | 29.8% | 10.6% | 4.0% | 1.4% | 0.4% |
| Korea Republic | A | 67.6% | 31.0% | 13.1% | 3.4% | 1.1% | 0.3% |
| Switzerland | B | 91.0% | 39.9% | 14.0% | 3.6% | 1.1% | 0.3% |
| South Africa | A | 66.3% | 30.1% | 12.1% | 3.8% | 1.3% | 0.3% |
| United States | D | 62.6% | 27.5% | 11.3% | 3.5% | 1.0% | 0.3% |
| Czechia | A | 63.4% | 26.8% | 11.1% | 3.1% | 1.1% | 0.2% |
| Australia | D | 49.9% | 19.8% | 7.6% | 2.1% | 0.6% | 0.2% |
| Austria | J | 65.0% | 19.1% | 6.6% | 2.2% | 0.6% | 0.1% |
| Tunisia | F | 28.6% | 10.6% | 3.7% | 1.0% | 0.2% | 0.1% |
| Scotland | C | 39.5% | 8.8% | 2.4% | 0.4% | 0.1% | 0.0% |
| Haiti | C | 37.0% | 8.4% | 2.2% | 0.3% | 0.0% | 0.0% |
| Saudi Arabia | H | 28.5% | 6.2% | 1.3% | 0.2% | 0.0% | 0.0% |
| Iraq | I | 17.7% | 4.0% | 0.6% | 0.1% | 0.0% | 0.0% |
| Cabo Verde | H | 34.5% | 8.3% | 1.8% | 0.3% | 0.1% | 0.0% |
| Jordan | J | 24.1% | 4.3% | 0.9% | 0.1% | 0.0% | 0.0% |
| Qatar | B | 14.6% | 2.1% | 0.2% | 0.0% | 0.0% | 0.0% |
| DR Congo | K | 26.5% | 6.0% | 1.5% | 0.3% | 0.0% | 0.0% |
| Uzbekistan | K | 24.7% | 5.3% | 1.1% | 0.2% | 0.0% | 0.0% |
| Canada | B | 69.8% | 17.2% | 3.2% | 0.6% | 0.1% | 0.0% |
| Curaçao | E | 19.8% | 4.7% | 1.0% | 0.2% | 0.0% | 0.0% |
| Iran | G | 58.7% | 20.0% | 4.5% | 0.8% | 0.2% | 0.0% |
| Egypt | G | 20.8% | 4.4% | 0.6% | 0.1% | 0.0% | 0.0% |
| Panama | L | 1.9% | 0.2% | 0.0% | 0.0% | 0.0% | 0.0% |

## Group-stage qualification probabilities

![Group qualification probabilities](../charts/wc2026_group_advance.png)


### Group A

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Mexico | 79.2% | 18.0% | 0.6% |
| Korea Republic | 67.6% | 13.1% | 0.3% |
| South Africa | 66.3% | 12.1% | 0.3% |
| Czechia | 63.4% | 11.1% | 0.2% |

### Group B

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Bosnia and Herzegovina | 94.3% | 18.2% | 0.7% |
| Switzerland | 91.0% | 14.0% | 0.3% |
| Canada | 69.8% | 3.2% | 0.0% |
| Qatar | 14.6% | 0.2% | 0.0% |

### Group C

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Brazil | 97.2% | 42.4% | 5.4% |
| Morocco | 88.1% | 24.7% | 2.0% |
| Scotland | 39.5% | 2.4% | 0.0% |
| Haiti | 37.0% | 2.2% | 0.0% |

### Group D

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Türkiye | 81.2% | 25.7% | 2.1% |
| Paraguay | 78.5% | 24.2% | 2.3% |
| United States | 62.6% | 11.3% | 0.3% |
| Australia | 49.9% | 7.6% | 0.2% |

### Group E

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Germany | 97.3% | 46.7% | 10.5% |
| Ecuador | 79.1% | 20.8% | 1.4% |
| Côte d'Ivoire | 71.4% | 13.9% | 0.4% |
| Curaçao | 19.8% | 1.0% | 0.0% |

### Group F

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Netherlands | 94.5% | 46.0% | 11.5% |
| Sweden | 82.0% | 30.0% | 3.6% |
| Japan | 61.3% | 14.3% | 0.8% |
| Tunisia | 28.6% | 3.7% | 0.1% |

### Group G

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Belgium | 97.2% | 37.0% | 5.6% |
| New Zealand | 89.9% | 27.4% | 3.1% |
| Iran | 58.7% | 4.5% | 0.0% |
| Egypt | 20.8% | 0.6% | 0.0% |

### Group H

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Spain | 98.8% | 39.9% | 7.2% |
| Uruguay | 93.0% | 29.2% | 3.0% |
| Cabo Verde | 34.5% | 1.8% | 0.0% |
| Saudi Arabia | 28.5% | 1.3% | 0.0% |

### Group I

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| France | 98.5% | 38.9% | 9.5% |
| Norway | 78.5% | 13.5% | 0.9% |
| Senegal | 71.3% | 9.3% | 0.5% |
| Iraq | 17.7% | 0.6% | 0.0% |

### Group J

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Argentina | 96.7% | 27.9% | 4.1% |
| Algeria | 81.2% | 11.7% | 0.7% |
| Austria | 65.0% | 6.6% | 0.1% |
| Jordan | 24.1% | 0.9% | 0.0% |

### Group K

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| Colombia | 98.9% | 43.3% | 11.0% |
| Portugal | 96.0% | 28.1% | 3.0% |
| DR Congo | 26.5% | 1.5% | 0.0% |
| Uzbekistan | 24.7% | 1.1% | 0.0% |

### Group L

| team | group_advance_pct | qf_pct | champion_pct |
| --- | --- | --- | --- |
| England | 98.7% | 31.9% | 4.9% |
| Croatia | 97.5% | 25.3% | 2.8% |
| Ghana | 87.1% | 10.6% | 0.4% |
| Panama | 1.9% | 0.0% | 0.0% |

## Methodology notes

- **Model**: Poisson regression + Dixon-Coles τ-correction fitted on the last 8
  World Cups (1994–2022) with exponential time-decay (γ=0.10/year).
- **Identifiability constraint**: Σ attack parameters = 0, so ratings are
  relative to the field average.
- **Debutants / teams with no WC finals history** (Curaçao, Haiti, Jordan, Iraq,
  Uzbekistan, DR Congo, Cabo Verde) use the global-mean parameters (attack=0,
  defense=0), corresponding to ≈1.0 expected goal each on neutral ground.
- **Host advantage**: Mexico, Canada, and USA receive home-field advantage only
  when listed as the home team at a venue in their own country.
- **Knockout bracket**: seeded pairing (seed 1 v 32, 2 v 31, …) since the
  official 2026 R32 bracket had not been published at the time of this run.
  Update `worldcup/tournament.py::_build_knockout_bracket` when it is.
- **Draws**: extra-time/shootout outcomes are 50/50 coin-flips (the model has
  no data on shootout-specific skill).
- **Uncertainty**: probabilities for small-probability events (e.g. Cabo Verde
  winning the tournament) have high Monte Carlo variance — treat as order-of-
  magnitude estimates only.

