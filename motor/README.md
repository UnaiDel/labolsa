# Motor de datos de La Bolsa

Descarga cada día los datos de Yahoo Finance, calcula las métricas y puntúa cada
valor según el documento «Criterios de oportunidad por dividendos». El resultado
se guarda en `../datos/ranking.json`, que leerá la web.

## Archivos

- `universo.py`: lista inicial de acciones, REITs y ETFs. Para añadir uno, escribe su ticker.
- `descarga.py`: la única parte que usa internet (librería `yfinance`).
- `metricas.py`: rentabilidad, medias de 5 años, PER histórico, años subiendo, payout, deuda...
- `puntuacion.py`: la fórmula de 0 a 100 y los filtros del universo.
- `ejecutar.py`: lo junta todo.

## Uso

```
pip install yfinance pandas
python ejecutar.py KO PEP O SCHD   # prueba rápida con 4 valores
python ejecutar.py                 # todo el universo (unos 10 minutos)
python -m pytest tests             # pruebas sin internet
```

## Limitaciones conocidas

- Yahoo solo da 4 años de cuentas anuales, así que el «PER mediano de 5 años» usa los 4 cierres fiscales disponibles.
- Para las REITs, Yahoo no publica el AFFO: se usa el FFO aproximado (beneficio + amortizaciones - plusvalías por ventas).
- Yahoo es una fuente gratuita y no oficial; algún día puede fallar un valor. El motor lo apunta en `errores` y sigue.
