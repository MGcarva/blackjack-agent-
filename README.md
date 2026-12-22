# Agente de Blackjack

Simulador de Blackjack en Python con un agente que juega con Estrategia Básica, conteo Hi-Lo y un modo online asistido. Todo está en un solo archivo: `blackjack_agent.py`.

## Qué incluye

- **Motor local:** 6 mazos (configurable) con penetración del 75 %. El crupier se planta en 17, incluido el 17 blando (S17). El Blackjack natural paga 3:2. Se puede pedir, plantarse, doblar (con cualquier mano de 2 cartas, también después de dividir) y dividir (hasta 4 manos; los Ases divididos reciben una sola carta). No hay rendición ni seguro.
- **Agente:** juega con las tablas completas de Estrategia Básica (manos duras, blandas y pares).
- **Conteo Hi-Lo:** calcula el RC y el TC. Es informativo y no cambia las jugadas del agente, salvo que cargues una política aprendida.
- **Aprendizaje:** entrena simulando millones de manos y busca desviaciones de la tabla según el TC.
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
| `python blackjack_agent.py learn` | Entrena al agente y valida el resultado. |
| `python blackjack_agent.py online --init` | Crea `site.json` de ejemplo. |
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

## Aprendizaje (`learn`)

El agente simula manos, prueba pedir, plantarse y doblar en cada situación (mano, carta del crupier y TC) y anota el resultado. Solo propone cambiar una jugada si la mejora es estadísticamente clara (z ≥ 3 por defecto). Guarda las desviaciones en `learned_policy.json` y valida contra manos nuevas.

**Resultado con 2.000.000 de manos:** no encontró ninguna desviación significativa. En la validación con 600.000 manos nuevas, la estrategia básica dio −0,37 % ± 0,15 % y el agente aprendido −0,40 % ± 0,15 %, que es lo mismo dentro del ruido. La estrategia básica ya es óptima sin información extra. Las desviaciones por conteo valen milésimas de punto por mano y harían falta decenas de millones de manos para detectarlas.

El mismo reporte muestra el EV por True Count y una apuesta sugerida. Es solo una guía.

| True Count | EV con apuesta fija |
|---|---|
| −3 | −2,5 % |
| 0 | −0,2 % |
| +3 o más | +2,7 % |

Para usar una política guardada: `--policy learned_policy.json` en `sim`, `casa` y `online`.

## Modo online

1. Ejecuta `python blackjack_agent.py online --init` y edita `site.json`.
2. En `site.json` pon la `url` (o pásala con `--url`) y los selectores CSS de los botones y las cartas. Se obtienen con clic derecho, Inspeccionar, en la página. `card_source` indica de dónde sale el valor de la carta: `text`, `aria-label`, `alt`, `title` o `class`. `decks` indica los mazos de la mesa para el conteo.
3. Prueba primero con `--advice-only`: el agente solo recomienda y tú haces los clics.
4. Cuando lea bien las cartas, ejecuta sin esa opción.

**Flujo:** se abre Chromium, tú inicias sesión y entras a la mesa, y pulsas ENTER en la consola. Antes de cada mano ves el conteo y te pregunta la apuesta. Confirmas con `s`. El agente reparte, lee las cartas y hace clic en la jugada de estrategia básica. Con `q` sales y con `r` reinicias el conteo cuando barajan.

## Reglas de seguridad

- **El agente nunca apuesta solo.** Cada ronda pide el monto por consola y una confirmación.
- `max_bet` en `site.json` pone un tope a la apuesta.
- Antes de usar dinero real, prueba en una mesa de práctica.
- Muchos casinos online prohíben los bots en sus términos de uso. Revísalos, porque pueden cerrar la cuenta y retener el saldo.

## Limitaciones

- El modo online no se ha probado contra ninguna página real. Los selectores hay que ajustarlos.
- En el modo online, las cartas de otros jugadores solo se cuentan si tus selectores las incluyen.
- El agente no detecta el barajado en línea: lo indicas con `r`.
- No hay rendición ni seguro.

## Archivos

- `blackjack_agent.py`: todo el programa.
- `site.json`: configuración del modo online.
- `learned_policy.json`: política aprendida (actualmente sin desviaciones).
- `browser_profile/`: sesión del navegador (se crea al usar el modo online).
