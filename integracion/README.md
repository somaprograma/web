# Del editor de pódcast a la web

Un solo archivo, `borrador.json`, lleva a la web lo que el sistema de edición ya sabe de un episodio. Los dos sistemas funcionan por separado: si uno falla, el otro sigue.

```
Sistema de edición            borrador.json              Panel de la web            Web pública
(vídeo final aprobado)  ───►  (título, resumen,  ───►  Episodios → borrador ───►  se ve en la próxima
                               capítulos, .srt…)        → una persona publica       actualización (≤ 3 h)
```

- Formato exacto: [episodio-web.schema.json](episodio-web.schema.json). Ejemplo inventado: [ejemplo.json](ejemplo.json).
- Comprobarlo: `python scripts/borrador.py validar borrador.json`.
- Crearlo con lo que el editor genera hoy: `python scripts/borrador.py crear CARPETA borrador.json`. Solo lee.

## Estados

| Estado | Quién lo pone | Dónde vive |
|---|---|---|
| `generado` | la máquina | en el archivo |
| `revisado` | una persona que lo ha leído (`revisado_por`) | en el archivo |
| borrador | al cargarlo en el panel | base de datos, privado |
| publicado | una persona, con el botón «Publicar en la web» | base de datos y web; queda apuntado quién y cuándo |

## Reglas

1. **Nada se publica solo.** El archivo no puede decir «publicado»: ese estado solo existe en el panel.
2. **Los tiempos son del vídeo final**, nunca de la grabación.
3. **Lo excluido no viaja.** `exclusiones` lleva el número de palabras y la huella (SHA-256) de cada frase quitada, no la frase. El validador comprueba que no aparece en la transcripción, títulos, resumen, capítulos, fragmentos ni textos para redes. La huella se calcula sobre la frase en minúsculas, sin tildes ni signos y con un espacio entre palabras (`huella()` en `scripts/borrador.py`).
4. **Sin cesión firmada no se publica.** Cada invitado lleva `cesion_firmada`.
5. **Repetir no duplica.** El episodio se identifica por su vídeo de YouTube en la web y por `ref` en el editor. Volver a cargar el archivo sustituye el borrador, no crea otro.
6. **Los originales no salen del editor.** Aquí no hay rutas, enlaces a la nube ni archivos de vídeo; de las imágenes solo el nombre, la huella y los derechos.
7. **Un error no toca los originales.** Ninguna pieza de la web escribe en las carpetas del editor.

## Cambios de formato

`version` sube cuando un cambio rompería a quien lea el archivo (quitar o renombrar un campo). Añadir un campo opcional no la sube. La web acepta la versión actual y la anterior durante un año.

## Pendiente de acordar con el proyecto Podcast-edicion

- Que el editor escriba él mismo `borrador.json` al aprobar el control de calidad, con `participantes` (de `episodio.yaml`) y `exclusiones` (de sus cortes editoriales).
- Subir la miniatura definitiva. Hoy la web usa la de YouTube.
