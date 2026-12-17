import importlib
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime

from bs4 import BeautifulSoup

import config
import entrada_imagen
import entrada_pagina
import entrada_texto
import salida_ma


class EntradasTest(unittest.TestCase):
    def test_epicos_anidados_no_comparten_estado(self):
        html = """<div class="epic-list">
            <div class="epic"><h3>Valakas</h3><span>Lv 85 Alive</span></div>
            <div class="epic"><h3>Baium</h3><span>Lv 75 Dead</span></div>
            <div class="epic"><h3>Core</h3><span>Estado desconocido</span></div>
            <div class="epic"><h3>Barakiel</h3><span>Alive</span></div>
            <table>
                <tr><td>Antharas Priest Cloe</td><td>Dead</td></tr>
                <tr><td>Orfen's Handmaiden</td><td>Alive</td></tr>
            </table>
        </div>"""
        datos = entrada_pagina._extraer_epicos(BeautifulSoup(html, "html.parser"))
        self.assertEqual(
            [(i["nombre"], i["estado"], i["nivel"]) for i in datos],
            [("Valakas", "VIVO", "85"), ("Baium", "MUERTO", "75")],
        )

    def test_web_puede_iniciarse_sin_gemini(self):
        with patch.object(config, "GEMINI_API_KEY", None), \
             patch.object(entrada_pagina.genai, "Client", side_effect=AssertionError("no inicializar")):
            importlib.reload(entrada_pagina)
        self.assertIsNone(entrada_pagina.client)

    def test_imagen_con_anio_no_interpreta_el_anio_como_hora(self):
        for texto in ("20/12/2026 21:45", "20/12/26 21:45"):
            with self.subTest(texto=texto):
                item = entrada_imagen._normalizar_registro(
                    "Valakas", texto, entrada_imagen.ZONA_ARGENTINA,
                )
                self.assertEqual(item["tiempo_str"], "20/12/2026 21:45")

    def test_imagen_con_lineas_inline_no_mezcla_jefes(self):
        datos = entrada_imagen._parsear_texto_crudo(
            "Valakas | 20/12/2026 21:45\nBaium | 21/12/2026 18:30",
        )
        self.assertEqual(
            [(i["nombre"], i["tiempo_str"]) for i in datos],
            [("Valakas", "20/12/2026 21:45"), ("Baium", "21/12/2026 18:30")],
        )

    def test_fecha_invalida_no_entra_en_la_memoria(self):
        with self.assertLogs("EntradaTexto", level="WARNING"):
            self.assertEqual(entrada_texto.procesar_y_ordenar_texto("Baium 31/02/2026 25:90"), [])
        with self.assertLogs("EntradaPagina", level="WARNING"):
            self.assertIsNone(entrada_imagen._normalizar_registro(
                "Baium", "31/02/2026 25:90", entrada_imagen.ZONA_ARGENTINA,
            ))

    def test_vivo_sin_fecha_no_inventa_un_datetime_extremo(self):
        datos = entrada_texto.procesar_y_ordenar_texto("Valakas VIVO")
        self.assertEqual(datos[0]["estado"], "VIVO")
        self.assertIsNone(datos[0]["datetime"])


class SalidaMaTest(unittest.IsolatedAsyncioTestCase):
    async def test_ma_admite_vivo_sin_fecha_junto_a_raid_programado(self):
        bot = MagicMock()
        canal = MagicMock()
        bot.get_channel.return_value = canal
        canal.send = AsyncMock()

        async def historial(**kwargs):
            if False:
                yield None

        canal.history.side_effect = historial
        imagen = MagicMock()
        imagen.convert.return_value = imagen
        datos = [
            {"nombre": "Valakas", "estado": "VIVO", "tiempo_str": "VIVO", "datetime": datetime.max},
            {"nombre": "Antharas", "datetime": datetime(2026, 12, 20, 21)},
        ]
        with patch.object(config, "MA_CHANNEL_ID", 1), \
             patch.object(salida_ma.Image, "open", return_value=imagen), \
             patch.object(salida_ma.ImageDraw, "Draw"), \
             patch.object(salida_ma.discord, "File"):
            await salida_ma.ejecutar(bot, datos)
        canal.send.assert_awaited_once()

