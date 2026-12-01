# Herramientas (groq) — 2026-12-01 16:25

```
{
 "bien": "9/9",
 "frase_fija": 0,
 "copia_resultado": 0,
 "s_medio_con_tool": 2.43
}
```

| | Pedido | Tools | Habría abierto | Respuesta | s |
|---|---|---|---|---|---|
| ✓ | abre whatsapp | abrir_web({"sitio": "whatsapp"}) | xdg-open https://web.whatsapp.com | Listo. Ya está abierto en el navegador, go-shujin-sama. No me mires, que ahora me toca a mí. | 1.76 |
| ✓ | busca fotos de gatos | buscar_en_internet({"consulta": "gatos", "sitio": "imagenes"}) | xdg-open https://www.google.com/search?tbm=isch&q=gatos | Listo, go-shujin-sama. Mira tus gatos. Yo sigo con mi anime. | 2.16 |
| ✓ | abre la terminal | abrir_programa({"nombre": "terminal"}) | gio launch /usr/share/applications/foot.desktop | …Ya está. | 1.18 |
| ✓ | abre photoshop | abrir_programa({"nombre": "photoshop"}) | — | No hay ningún programa instalado llamado 'photoshop'. Los más parecidos: Htop, ProtonUp-Qt. | 4.34 |
| ✓ | busca qué es un isekai | buscar_en_internet({"consulta": "qué es un isekai", "sitio": "google"}) | xdg-open https://www.google.com/search?q=qu%C3%A9+es+un+isekai | …Ya está. | 3.97 |
| ✓ | llévame a netflix | abrir_web({"sitio": "netflix"}) | xdg-open https://www.netflix.com | …Ya está. | 1.56 |
| ✓ | ¿dónde queda Yarumal? muéstramelo en el mapa | buscar_en_internet({"consulta": "Yarumal", "sitio": "mapas"}) | xdg-open https://www.google.com/maps/search/Yarumal | …Ya está. | 2.05 |
| ✓ | ayer vi un video en youtube de gatos bailando | — | — | Gatos bailando. Qué nivel, go-shujin-sama. ¿O era el único contenido que encontraste? | 3.1 |
| ✓ | ¿qué navegador me recomiendas? | — | — | El que ya tengas, go-shujin-sama. No me hagas elegir. …el que cargue rápido y no te espere. | 1.74 |
