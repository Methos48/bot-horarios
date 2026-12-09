import asyncio
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import salida_raid
import salida_raid_salio


class PublicacionRaidTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        salida_raid.MEMORIA_PUBLICAR_RAIDS_ANTES.clear()
        salida_raid.MEMORIA_PUBLICAR_RAIDS.clear()
        salida_raid_salio.MEMORIA_DUPLICADOS.clear()
        self.addCleanup(salida_raid.MEMORIA_PUBLICAR_RAIDS_ANTES.clear)
        self.addCleanup(salida_raid.MEMORIA_PUBLICAR_RAIDS.clear)
        self.addCleanup(salida_raid_salio.MEMORIA_DUPLICADOS.clear)
        self.canales = [SimpleNamespace(id=i) for i in (1, 2, 3)]

    async def test_aviso_antes_reintenta_solo_canales_pendientes(self):
        ahora = datetime(2026, 12, 9, 17, 0, tzinfo=salida_raid.ZONA_ARGENTINA)
        item = {"nombre": "Demon Falston", "datetime": ahora + timedelta(minutes=10)}
        enviados = []
        falla = True

        async def enviar(canales, ruta, nombre):
            nonlocal falla
            for canal in canales:
                if canal.id == 2 and falla:
                    falla = False
                    raise OSError("canal no disponible")
                enviados.append(canal.id)

        with patch.object(salida_raid, "buscar_antes", return_value="imagen.png"), \
             patch.object(salida_raid, "enviar_archivo_canales", side_effect=enviar):
            with self.assertRaises(OSError):
                await salida_raid.procesar_un_raid_publicar_antes(
                    self.canales[0], None, item, "raid_60_plus", ahora, self.canales[1:]
                )
            await salida_raid.procesar_un_raid_publicar_antes(
                self.canales[0], None, item, "raid_60_plus", ahora, self.canales[1:]
            )
            await salida_raid.procesar_un_raid_publicar_antes(
                self.canales[0], None, item, "raid_60_plus", ahora, self.canales[1:]
            )
        self.assertEqual(enviados, [1, 2, 3])

    async def test_aviso_diario_reintenta_solo_canales_pendientes(self):
        ahora = datetime(2026, 12, 9, 10, 0, tzinfo=salida_raid.ZONA_ARGENTINA)
        item = {"nombre": "Valakas", "datetime": ahora.replace(hour=21)}
        enviados = []
        falla = True

        async def enviar(canales, img, nombre):
            nonlocal falla
            for canal in canales:
                if canal.id == 2 and falla:
                    falla = False
                    raise OSError("canal no disponible")
                enviados.append(canal.id)

        imagen = SimpleNamespace(convert=lambda modo: SimpleNamespace(close=lambda: None))
        with patch.object(salida_raid, "buscar_tema", return_value="imagen.png"), \
             patch.object(salida_raid.Image, "open", return_value=imagen), \
             patch.object(salida_raid, "estampar_hora"), \
             patch.object(salida_raid, "enviar_imagen_canales", side_effect=enviar):
            with self.assertRaises(OSError):
                await salida_raid.procesar_un_raid_publicar(self.canales, item, "raid_60_plus", ahora)
            await salida_raid.procesar_un_raid_publicar(self.canales, item, "raid_60_plus", ahora)
            await salida_raid.procesar_un_raid_publicar(self.canales, item, "raid_60_plus", ahora)
        self.assertEqual(enviados, [1, 2, 3])

    async def test_salio_reintenta_solo_canales_pendientes(self):
        enviados = []
        falla = True

        async def enviar(canal, ruta, nombre, img=None):
            nonlocal falla
            if canal.id == 2 and falla:
                falla = False
                raise OSError("canal no disponible")
            enviados.append(canal.id)

        canales = {1: self.canales[0], 1556550803928653844: self.canales[1],
                   1556552846168821832: self.canales[2]}
        with patch.object(salida_raid_salio.config, "ENVIAR_MENSAJE_CHANNEL_ID", 1), \
             patch.object(salida_raid_salio, "PUBLICAR_SERVIDOR_2", "si"), \
             patch.object(salida_raid_salio, "plantilla", return_value="imagen.png"), \
             patch.object(salida_raid_salio, "canal", side_effect=lambda bot, id_: canales[id_]), \
             patch.object(salida_raid_salio, "enviar_a_canal", side_effect=enviar):
            with self.assertRaises(OSError):
                await salida_raid_salio.publicar(None, "Demon Falston", "2", clave="raid|salio")
            await salida_raid_salio.publicar(None, "Demon Falston", "2", clave="raid|salio")
            await salida_raid_salio.publicar(None, "Demon Falston", "2", clave="raid|salio")
        self.assertEqual(enviados, [1, 2, 3])

    async def test_salida_especial_reintenta_tras_fallo(self):
        ahora = datetime(2026, 12, 9, 17, 0, tzinfo=salida_raid_salio.ZONA_ARGENTINA)
        item = {"nombre": "Baium", "estado": "VIVO"}
        salida_raid_salio.ESTADO_ANTERIOR_VIVO_MUERTO["baium"] = "muerto"
        self.addCleanup(salida_raid_salio.ESTADO_ANTERIOR_VIVO_MUERTO.clear)
        self.addCleanup(salida_raid_salio.MEMORIA_SALIDA_ESPECIALES.clear)
        with patch.object(salida_raid_salio, "publicar", new_callable=AsyncMock,
                          side_effect=[OSError("canal no disponible"), True]) as publicar:
            with self.assertRaises(OSError):
                await salida_raid_salio.procesar_especial_vivo_muerto(None, item, "vivo_o_muerto", ahora)
            await salida_raid_salio.procesar_especial_vivo_muerto(None, item, "vivo_o_muerto", ahora)
            await salida_raid_salio.procesar_especial_vivo_muerto(None, item, "vivo_o_muerto", ahora)
        self.assertEqual(publicar.await_count, 2)

    async def test_salio_no_repite_el_mismo_canal_en_distintos_servidores(self):
        destinos = {
            1: self.canales[0],
            1556550803928653844: SimpleNamespace(id=1),
            1556552846168821832: self.canales[1],
        }
        with patch.object(salida_raid_salio.config, "ENVIAR_MENSAJE_CHANNEL_ID", 1), \
             patch.object(salida_raid_salio, "PUBLICAR_SERVIDOR_2", "si"), \
             patch.object(salida_raid_salio, "plantilla", return_value="imagen.png"), \
             patch.object(salida_raid_salio, "canal", side_effect=lambda bot, id_: destinos[id_]), \
             patch.object(salida_raid_salio, "enviar_a_canal", new_callable=AsyncMock) as enviar:
            await salida_raid_salio.publicar(None, "Demon Falston", "2", clave="raid|salio")
        self.assertEqual([llamada.args[0].id for llamada in enviar.await_args_list], [1, 2])

    async def test_monitor_salio_se_inicia_una_sola_vez(self):
        bot = SimpleNamespace(wait_until_ready=AsyncMock())
        with patch.object(salida_raid_salio, "_MONITOREO_SALIO_INICIADO", False), \
             patch.object(salida_raid_salio, "servicio_publicar_raids_salio", new_callable=AsyncMock) as servicio:
            await asyncio.gather(
                salida_raid_salio.iniciar_monitoreo_permanente_salio(bot),
                salida_raid_salio.iniciar_monitoreo_permanente_salio(bot),
            )
            await asyncio.sleep(0)
        servicio.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
