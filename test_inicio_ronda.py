import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import config

with patch.object(config, "GEMINI_API_KEY", "test"):
    import main


class InicioRondaTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.parches = [
            patch.object(main, "MEMORIA_JEFES", {
                "raid_60_plus": [], "raid_60_menos": [], "vivo_o_muerto": [],
            }),
            patch.object(main, "SALIDAS_WEB_INICIALES_ENVIADAS", False),
            patch.object(main, "PRIMERA_LECTURA_WEB", asyncio.Event()),
            patch.object(main, "PRIMERA_LECTURA_EPICA", asyncio.Event()),
            patch.object(main, "WEB_INICIAL_VALIDA", False),
            patch.object(main, "RONDA_LOCK", asyncio.Lock()),
            patch.object(main, "guardar_memoria_a_json_completa"),
            patch.object(main, "aplicar_offset_web", side_effect=lambda datos, offset: datos),
            patch.object(main.entrada_pagina, "obtener_datos_web", return_value=(
                [
                    {"nombre": "Raid", "nivel": 60, "tiempo_str": "12:00"},
                    {"nombre": "Valakas", "nivel": 85, "tiempo_str": "12:00"},
                ], [],
            )),
            patch.object(main.entrada_pagina, "obtener_datos_especiales_web", return_value=[
                {"nombre": "Valakas", "estado": "VIVO"},
            ]),
            patch.object(main.salida_ronda, "ejecutar", new_callable=AsyncMock),
            patch.object(main.salida_low, "ejecutar", new_callable=AsyncMock),
        ]
        for parche in self.parches:
            parche.start()
            self.addCleanup(parche.stop)

    async def test_primeras_lecturas_publican_una_sola_ronda(self):
        await asyncio.gather(main.auto_monitor_web.coro(), main.auto_monitor_epic.coro())
        main.salida_ronda.ejecutar.assert_awaited_once()
        main.salida_low.ejecutar.assert_awaited_once()
        registros = main.salida_ronda.ejecutar.await_args.args[1]
        self.assertEqual(next(r for r in registros if r["nombre"] == "Valakas")["estado"], "VIVO")

    async def test_cambio_epico_posterior_actualiza_ronda(self):
        await asyncio.gather(main.auto_monitor_epic.coro(), main.auto_monitor_web.coro())
        main.entrada_pagina.obtener_datos_especiales_web.return_value = [
            {"nombre": "Valakas", "estado": "MUERTO"},
        ]
        await main.auto_monitor_epic.coro()
        self.assertEqual(main.salida_ronda.ejecutar.await_count, 2)

    async def test_sin_datos_normales_actualiza_ronda_epica(self):
        main.entrada_pagina.obtener_datos_web.return_value = ([], [])
        await asyncio.gather(main.auto_monitor_web.coro(), main.auto_monitor_epic.coro())
        main.salida_ronda.ejecutar.assert_awaited_once()
        main.salida_low.ejecutar.assert_not_awaited()

    async def test_fallo_epico_no_bloquea_publicacion_inicial(self):
        main.entrada_pagina.obtener_datos_especiales_web.side_effect = OSError("web inaccesible")
        await asyncio.gather(main.auto_monitor_web.coro(), main.auto_monitor_epic.coro())
        main.salida_ronda.ejecutar.assert_awaited_once()
        main.salida_low.ejecutar.assert_awaited_once()

    async def test_publicaciones_concurrentes_se_serializan(self):
        iniciada = asyncio.Event()
        terminar = asyncio.Event()

        async def enviar(*args):
            iniciada.set()
            await terminar.wait()

        main.salida_ronda.ejecutar.side_effect = enviar
        primera = asyncio.create_task(main.disparar_salida_ronda_si_cambio(main.bot))
        await iniciada.wait()
        segunda = asyncio.create_task(main.disparar_salida_ronda_si_cambio(main.bot))
        await asyncio.sleep(0)
        main.salida_ronda.ejecutar.assert_awaited_once()
        terminar.set()
        await asyncio.gather(primera, segunda)
        self.assertEqual(main.salida_ronda.ejecutar.await_count, 2)


if __name__ == "__main__":
    unittest.main()
