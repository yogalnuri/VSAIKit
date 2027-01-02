---
name: "ext-test-report"
description: "Genera el informe final de las pruebas de la extensión de VS Code de Argos con el resultado de cada prueba de conexión con IA, RAG y skills."
license: "MIT"
compatibility: ""
allowed-tools: ""
---

# Informe de pruebas de la extensión

## Cuándo activar esta Skill
Utiliza este procedimiento cuando el usuario solicite:
- Un informe o resumen de las pruebas realizadas.
- Un resultado consolidado tras ejecutar `ext-connection-check` o `ext-rag-check`.

## Procedimiento
1. Recopila los resultados de todas las pruebas ejecutadas en la sesión.
2. Asigna a cada una un estado: PASS, FAIL o NO EJECUTADA.
3. Para cada FAIL, indica el síntoma observado y el paso que falló.
4. Genera la tabla final:

| # | Área | Prueba | Resultado | Evidencia |
|---|---|---|---|---|

5. Cierra con el resumen: `Total: X PASS, Y FAIL, Z NO EJECUTADA`.

## Resultado esperado
- Una tabla completa, sin pruebas omitidas sin explicación.
- Ningún dato sensible en la evidencia.

## Exclusiones
- No marques como PASS una prueba que no se ejecutó.
