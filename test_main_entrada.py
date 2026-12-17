import asyncio
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import main


class EntradaManualTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.ruta = Path(temporal.name) / "jefes.json"
        self.bot = SimpleNamespace(user=SimpleNamespace(id=2), process_commands=AsyncMock())
        for parche in (
            patch.object(main, "bot", self.bot),
            patch.object(main, "ARCHIVO_JSON", str(self.ruta)),
            patch.object(main, "MEMORIA_JEFES", {"raid_60_plus": [], "raid_60_menos": [], "vivo_o_muerto": []}),
            patch.object(main, "json_lock", asyncio.Lock()),
            patch.object(main.config, "CARGAR_HORARIO_CHANNEL_ID", 1),
            patch.object(main, "disparar_salidas_manuales", new_callable=AsyncMock),
            patch.object(main, "disparar_salida_ronda_si_cambio", new_callable=AsyncMock),
        ):
            parche.start()
            self.addCleanup(parche.stop)

    def mensaje(self, texto):
        return SimpleNamespace(
            author=SimpleNamespace(id=3), channel=SimpleNamespace(id=1),
            attachments=[], content=texto, delete=AsyncMock(),
        )

    async def test_recibe_guarda_y_borra_texto_con_horarios(self):
        mensaje = self.mensaje("Balrog 17/12/26 20:30\nValakas 22/12/26 22:00")
        await main.on_message(mensaje)
        mensaje.delete.assert_awaited_once()
        datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        self.assertEqual(
            [(i["nombre"], i["tiempo_str"]) for i in datos["raid_60_plus"]],
            [("Balrog", "17/12/2026 20:30"), ("Valakas", "22/12/2026 22:00")],
        )
        main.disparar_salidas_manuales.assert_awaited_once()
        main.disparar_salida_ronda_si_cambio.assert_awaited_once()

    async def test_mensaje_sin_contenido_no_se_ignora_silenciosamente(self):
        mensaje = self.mensaje("")
        with self.assertLogs("BotMain", level="WARNING") as logs:
            await main.on_message(mensaje)
        self.assertTrue(any("Message Content Intent" in linea for linea in logs.output))
        mensaje.delete.assert_not_awaited()
        self.assertFalse(self.ruta.exists())

    async def test_detecta_permisos_que_impiden_recibir_y_borrar(self):
        canal = MagicMock(spec=discord.TextChannel)
        canal.permissions_for.return_value = SimpleNamespace(
            view_channel=False, read_message_history=False, manage_messages=False,
        )
        self.bot.get_channel = lambda canal_id: canal
        self.bot.intents = SimpleNamespace(message_content=True)
        with self.assertLogs("BotMain", level="WARNING") as logs:
            await main.verificar_canal_carga(self.bot)
        self.assertTrue(any("Ver canal" in linea for linea in logs.output))
        self.assertTrue(any("Gestionar mensajes" in linea for linea in logs.output))

    async def test_web_bloqueada_no_impide_recibir_guardar_y_borrar_texto(self):
        self.bot.wait_until_ready = AsyncMock()
        loop = asyncio.get_running_loop()
        normal_iniciado = asyncio.Event()
        epico_iniciado = asyncio.Event()
        liberar = threading.Event()

        def consultar_normal():
            loop.call_soon_threadsafe(normal_iniciado.set)
            liberar.wait(timeout=3)
            return [], []

        def consultar_epico():
            loop.call_soon_threadsafe(epico_iniciado.set)
            liberar.wait(timeout=3)
            return []

        with patch.object(main, "PRIMERA_LECTURA_WEB", asyncio.Event()), \
             patch.object(main, "PRIMERA_LECTURA_EPICA", asyncio.Event()), \
             patch.object(main.entrada_pagina, "obtener_datos_web", side_effect=consultar_normal), \
             patch.object(main.entrada_pagina, "obtener_datos_especiales_web", side_effect=consultar_epico):
            tareas = [
                asyncio.create_task(main.auto_monitor_web.coro()),
                asyncio.create_task(main.auto_monitor_epic.coro()),
            ]
            try:
                await asyncio.gather(normal_iniciado.wait(), epico_iniciado.wait())
                mensaje = self.mensaje("Balrog 17/12/26 20:30\nValakas 22/12/26 22:00")
                await asyncio.wait_for(main.on_message(mensaje), timeout=1)
                mensaje.delete.assert_awaited_once()
                self.assertEqual(len(json.loads(self.ruta.read_text(encoding="utf-8"))["raid_60_plus"]), 2)
                self.assertTrue(all(not tarea.done() for tarea in tareas))
            finally:
                liberar.set()
                await asyncio.gather(*tareas)
