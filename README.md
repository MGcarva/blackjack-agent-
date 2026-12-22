# Agente de Blackjack

Simulador de Blackjack en Python con un agente que juega con Estrategia Básica, conteo Hi-Lo y un modo online asistido. El programa es `blackjack_agent.py`; el aprendizaje está en `learning.py`.

## Qué incluye

- **Motor local:** 6 mazos (configurable) con penetración del 75 %. El crupier se planta en 17, incluido el 17 blando (S17). El Blackjack natural paga 3:2. Se puede pedir, plantarse, doblar (con cualquier mano de 2 cartas, también después de dividir) y dividir (hasta 4 manos; los Ases divididos reciben una sola carta). No hay rendición ni seguro.
- **Agente:** juega con las tablas completas de Estrategia Básica (manos duras, blandas y pares).
- **Conteo Hi-Lo:** calcula el RC y el TC, y ajusta las jugadas cuando el conteo lo justifica (por ejemplo, plantarse con 16 contra 10 si el TC es alto).
- **Memoria por sitio:** aprende de cada ronda y lo conserva entre sesiones.
- **Modo online:** el agente lee las cartas de una página web y juega tus manos con Playwright.

## Instalación

```
python --version        # Python 3.10 o superior
pip install playwright  # solo para el modo online
playwright install chromium
```

## Modos de uso

Si ejecutas el archivo sin argumentos, abre el modo `casa`.

| Comando | Qué hace |
|---|---|
| `python blackjack_agent.py casa` | El agente (1.000.000) juega contra la casa (10.000.000). Tú pones cada apuesta por consola. |
| `python blackjack_agent.py step` | Partida paso a paso, mostrando cada carta y decisión. |
| `python blackjack_agent.py sim -n 10000 --bet 10` | Simulación rápida de N manos con resumen estadístico. |
| `python blackjack_agent.py sim -n 100000 --counting` | Igual, y añade el EV por True Count. |
| `python blackjack_agent.py learn` | Entrena al agente por simulación y valida el resultado. |
| `python blackjack_agent.py memoria` | Muestra lo aprendido en cada sitio. |
| `python blackjack_agent.py online --init` | Crea `site.json` de ejemplo. |
| `python blackjack_agent.py online --check` | Muestra qué lee cada selector, sin jugar. |
| `python blackjack_agent.py online --config site.json` | Juega tus manos en una URL real. |

### Modo `casa`

Límites por defecto: apuesta mínima $1.000 y máxima $100.000. Se cambian con `--bankroll`, `--house`, `--min-bet`, `--max-bet`, `--decks` y `--seed`.

En cada ronda ves los saldos, el conteo y las cartas restantes. Escribes el monto y confirmas con `s`. `5000 x20` repite 20 rondas con la misma apuesta después de una sola confirmación. `q` sale. La partida termina si se quiebra el agente o la casa. La casa no acepta apuestas mayores que su saldo dividido entre 1,5, para poder pagar un Blackjack.

### Resumen final

Todos los modos muestran al terminar: rondas jugadas, victorias, derrotas y empates, saldo inicial y final, mínimo y máximo, evolución del saldo y EV.

## RC y TC

- **RC (Running Count):** suma corriente. Cartas 2 a 6 suman +1, 7 a 9 suman 0, y 10, J, Q, K, A restan 1. Un RC alto significa que quedan más cartas altas, lo que favorece al jugador.
- **TC (True Count):** RC dividido entre los mazos que quedan. Ejemplo: RC +6 con 3 mazos restantes da TC +2.
- Con TC de +1 o menos, la casa tiene ventaja. Con TC de +2 o más, la ventaja pasa al jugador.

## Cómo aprende en cada ronda

Los modos `casa`, `step` y `online` guardan cada ronda en `memory/<sitio>.json` (resumen) y `memory/<sitio>.jsonl` (historial). Con eso el agente afina su modelo de la mesa y recalcula la mejor jugada:

| Qué aprende | Cuándo | Efecto |
|---|---|---|
| Si el crupier pide o se planta con 17 blando | La primera vez que ocurre | Cambia 3 casillas de la tabla y las desviaciones |
| Si las cartas salen como en un mazo normal | Desde 300 cartas, y solo con evidencia muy fuerte (p < 0,0001) | Avisa y recalcula con las frecuencias observadas |

Las victorias y derrotas se registran, pero **no** cambian las jugadas. En pocas manos son casi todo azar: tras 100 rondas el resultado oscila ±11 % solo por suerte. Un agente que cambiara de jugada por haber perdido jugaría peor.

Aprender no elimina la ventaja de la casa si el sitio baraja en cada mano. Con `--no-memory` juega con la tabla fija y no guarda nada.

Medido con las mismas cartas para ambas estrategias y apuesta fija: ajustar las jugadas por conteo mejora el EV +0,09 % ± 0,01 % por ronda (5 millones de rondas, 6 mazos, 75 % de penetración).

## Entrenamiento por simulación (`learn`)

El agente simula manos, prueba pedir, plantarse y doblar en cada situación (mano, carta del crupier y TC) y anota el resultado. Solo propone cambiar una jugada si la mejora es estadísticamente clara (z ≥ 3 por defecto). Guarda las desviaciones en `learned_policy.json` y valida contra manos nuevas.

**Resultado con 2.000.000 de manos** (medido antes de corregir la tabla a S17)**:** no encontró ninguna desviación significativa. En la validación con 600.000 manos nuevas, la estrategia básica dio −0,37 % ± 0,15 % y el agente aprendido −0,40 % ± 0,15 %, que es lo mismo dentro del ruido. La estrategia básica ya es óptima sin información extra. Las desviaciones por conteo existen, pero valen tan poco por mano que este método necesitaría muchas más manos para verlas. Por eso la memoria las calcula en lugar de buscarlas por ensayo.

El mismo reporte muestra el EV por True Count y una apuesta sugerida. Es solo una guía.

| True Count | EV con apuesta fija |
|---|---|
| −3 | −2,5 % |
| 0 | −0,2 % |
| +3 o más | +2,7 % |

Para usar una política guardada: `--policy learned_policy.json` en `sim`, `casa` y `online`.

## Modo online

1. Edita `site.json`, ya incluido (`online --init --config otro.json` crea uno nuevo).
2. En `site.json` pon la `url` (o pásala con `--url`) y los selectores CSS de los botones y las cartas. Se obtienen con clic derecho, Inspeccionar, en la página. `card_source` indica de dónde sale el valor de la carta: `text`, `aria-label`, `alt`, `title` o `class`. `decks` indica los mazos de la mesa para el conteo. Deja `shuffle_every_round` en `true` si el sitio baraja en cada mano (lo normal en juegos gratis): el conteo no sirve ahí y se desactiva. Si la mesa está dentro de un iframe, pon su selector en `frame`.
3. Comprueba la lectura con `online --check`: las cartas deben salir bien y la tapada como `None`.
4. Prueba con `--advice-only`: el agente solo recomienda y tú haces los clics.
5. Cuando lea bien las cartas, ejecuta sin esa opción.

**Flujo:** se abre Chromium, tú inicias sesión y entras a la mesa, y pulsas ENTER en la consola. Antes de cada mano ves el conteo y te pregunta la apuesta. Confirmas con `s`. El agente reparte, lee las cartas y hace clic en la jugada de estrategia básica. Con `q` sales y con `r` reinicias el conteo cuando barajan.

## Reglas de seguridad

- **El agente nunca apuesta solo.** Cada ronda pide el monto por consola y una confirmación.
- `max_bet` en `site.json` pone un tope a la apuesta.
- Antes de usar dinero real, prueba en una mesa de práctica.
- Muchos casinos online prohíben los bots en sus términos de uso. Revísalos, porque pueden cerrar la cuenta y retener el saldo.

## Limitaciones

- El modo online está probado contra una mesa simulada (`tests/mesa.html`), no contra ninguna página real. Los selectores hay que ajustarlos.
- Solo funciona si las cartas son elementos HTML. Muchos juegos las dibujan en un `<canvas>`, y ahí no hay nada que leer con selectores.
- Supone que el crupier mira si tiene Blackjack antes de que juegues.
- En el modo online, las cartas de otros jugadores solo se cuentan si tus selectores las incluyen.
- El agente no detecta el barajado en línea: lo indicas con `r`.
- No hay rendición ni seguro.

## Archivos

- `blackjack_agent.py`: motor, modos y lectura de la mesa online.
- `learning.py`: cálculo del EV de cada jugada y memoria.
- `memory/`: lo aprendido por sitio (se crea al jugar; no se sube a git).
- `tests/`: pruebas. Se ejecutan con `python -m pytest tests`.
- `site.json`: configuración del modo online.
- `learned_policy.json`: política aprendida (actualmente sin desviaciones).
- `browser_profile/`: sesión del navegador (se crea al usar el modo online).
