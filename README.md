# La Bolsa

Web personal para encontrar oportunidades de compra por dividendo en EE. UU. y seguir una cartera a largo plazo.

- **Ranking** de acciones, REITs y ETFs con nota de 0 a 100: mitad seguridad del dividendo, mitad precio frente a su propia historia. Criterios completos en el documento «Criterios de oportunidad por dividendos».
- **Mi cartera**: añades ticker, acciones y precio medio; ves valor, dividendos por año y por mes, peso por sector y avisos de zona de compra. Se guarda solo en tu navegador (se puede exportar e importar).

## Cómo funciona

1. `motor/` (Python) descarga los datos de Yahoo Finance y escribe `datos/ranking.json`.
2. La acción **Actualizar datos** lo ejecuta de lunes a viernes a las 23:30 (hora de Madrid) y guarda el resultado en el repositorio.
3. La acción **Publicar web** sube `index.html` y `datos/` a GitHub Pages.

Para lanzarla a mano: pestaña *Actions* → *Actualizar datos* → *Run workflow*.

Herramienta de filtrado, no recomendación de inversión.
