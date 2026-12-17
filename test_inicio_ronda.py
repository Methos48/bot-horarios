import asyncio
import threading
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from datetime import datetime
from pathlib import Path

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
            patch.object(main.bot, "wait_until_ready", new_callable=AsyncMock),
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

    async def comprobar_consulta_no_bloqueante(self, consulta, monitor):
        iniciada = asyncio.Event()
        liberar = threading.Event()
        liberada_a_tiempo = []
        loop = asyncio.get_running_loop()
        resultado = consulta.return_value

        def consultar():
            loop.call_soon_threadsafe(iniciada.set)
            liberada_a_tiempo.append(liberar.wait(timeout=1))
            return resultado

        async def atender_discord():
            await iniciada.wait()
            liberar.set()

        main.PRIMERA_LECTURA_WEB.set()
        main.PRIMERA_LECTURA_EPICA.set()
        consulta.side_effect = consultar
        await asyncio.gather(monitor.coro(), atender_discord())
        self.assertEqual(liberada_a_tiempo, [True])

    async def test_consulta_normal_no_bloquea_bucle_discord(self):
        await self.comprobar_consulta_no_bloqueante(
            main.entrada_pagina.obtener_datos_web, main.auto_monitor_web,
        )

    async def test_consulta_epica_no_bloquea_bucle_discord(self):
        await self.comprobar_consulta_no_bloqueante(
            main.entrada_pagina.obtener_datos_especiales_web, main.auto_monitor_epic,
        )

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

    async def test_ronda_vivo_no_destruye_fecha_programada(self):
        fecha = datetime(2026, 12, 20, 21, tzinfo=main.ZONA_ARGENTINA)
        main.MEMORIA_JEFES["raid_60_plus"] = [
            {"nombre": "Valakas", "nivel": 85, "datetime": fecha, "tiempo_str": "20/12/2026 21:00"},
        ]
        main.MEMORIA_JEFES["vivo_o_muerto"] = [{"nombre": "Valakas", "estado": "VIVO"}]
        await main.disparar_salida_ronda_si_cambio(main.bot)
        self.assertEqual(main.MEMORIA_JEFES["raid_60_plus"][0]["datetime"], fecha)
        self.assertEqual(main.MEMORIA_JEFES["raid_60_plus"][0]["tiempo_str"], "20/12/2026 21:00")
        self.assertEqual(main.salida_ronda.ejecutar.await_args.args[1][0]["estado"], "VIVO")

    async def test_lectura_epica_parcial_no_borra_estado_de_otros(self):
        main.MEMORIA_JEFES["vivo_o_muerto"] = [
            {"nombre": "Valakas", "estado": "VIVO"},
            {"nombre": "Baium", "estado": "MUERTO"},
        ]
        main.entrada_pagina.obtener_datos_especiales_web.return_value = [
            {"nombre": "Baium", "estado": "VIVO"},
        ]
        main.PRIMERA_LECTURA_EPICA.set()
        await main.auto_monitor_epic.coro()
        self.assertEqual(
            {i["nombre"]: i["estado"] for i in main.MEMORIA_JEFES["vivo_o_muerto"]},
            {"Valakas": "VIVO", "Baium": "VIVO"},
        )


class CicloVidaTest(unittest.IsolatedAsyncioTestCase):
    async def test_reconexiones_no_acumulan_monitores_y_cierre_los_cancela(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        ruta_json = Path(temporal.name) / "jefes_activos.json"
        bot = main.BotHorarios(command_prefix="!", intents=main.intents)
        iniciados = asyncio.Event()
        cuenta = 0

        async def servicio(*args):
            nonlocal cuenta
            cuenta += 1
            if cuenta == 3:
                iniciados.set()
            await asyncio.Event().wait()

        with patch.object(main, "bot", bot), \
             patch.object(main, "ARCHIVO_JSON", str(ruta_json)), \
             patch.object(main, "verificar_canal_carga", new_callable=AsyncMock), \
             patch.object(bot.tree, "sync", new_callable=AsyncMock, return_value=[]), \
             patch.object(main.auto_monitor_web, "start") as web, \
             patch.object(main.auto_monitor_epic, "start") as epic, \
             patch.object(main.salida_raid, "iniciar_monitoreo_permanente_raids", side_effect=servicio), \
             patch.object(main.salida_raid_salio, "iniciar_monitoreo_permanente_salio", side_effect=servicio), \
             patch.object(main.salida_bot, "iniciar_monitoreo_salida_bot", side_effect=servicio), \
             patch.object(main.commands.Bot, "close", new_callable=AsyncMock):
            try:
                await bot.setup_hook()
                self.assertTrue(ruta_json.exists())
                await iniciados.wait()
                originales = dict(bot.monitores)
                await bot.setup_hook()
                for _ in range(10):
                    await main.on_ready()
                self.assertEqual(bot.monitores, originales)
                self.assertEqual(cuenta, 3)
                web.assert_called_once()
                epic.assert_called_once()
            finally:
                await bot.close()
            self.assertTrue(all(t.cancelled() for t in originales.values()))


if __name__ == "__main__":
    unittest.main()
