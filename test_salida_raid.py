import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import salida_raid
import salida_raid_salio
from persistencia import RegistroAnuncios


class PublicacionRaidTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.ruta_registro = Path(temporal.name) / "anuncios.json"
        registro = RegistroAnuncios(self.ruta_registro)
        for modulo in (salida_raid, salida_raid_salio):
            parche = patch.object(modulo, "registro_anuncios", registro)
            parche.start()
            self.addCleanup(parche.stop)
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
        self.assertCountEqual(enviados, [1, 2, 3])

    async def test_tres_avisos_antes_concurrentes_no_triplican_envios(self):
        ahora = datetime(2026, 12, 9, 17, 0, tzinfo=salida_raid.ZONA_ARGENTINA)
        item = {"nombre": "Demon Falston", "datetime": ahora + timedelta(minutes=10)}
        enviados = []

        async def enviar(canales, ruta, nombre):
            await asyncio.sleep(0)
            enviados.extend(c.id for c in canales)

        with patch.object(salida_raid, "buscar_antes", return_value="imagen.png"), \
             patch.object(salida_raid, "enviar_archivo_canales", side_effect=enviar):
            await asyncio.gather(*(
                salida_raid.procesar_un_raid_publicar_antes(
                    self.canales[0], None, item, "raid_60_plus", ahora, self.canales[1:]
                ) for _ in range(3)
            ))
        self.assertCountEqual(enviados, [1, 2, 3])

    async def test_tres_salio_concurrentes_no_triplican_envios(self):
        enviados = []
        destinos = {1: self.canales[0], 1556552846168821832: self.canales[1]}

        async def enviar(canal, *args):
            await asyncio.sleep(0)
            enviados.append(canal.id)

        with patch.object(salida_raid_salio.config, "ENVIAR_MENSAJE_CHANNEL_ID", 1), \
             patch.object(salida_raid_salio, "plantilla", return_value="imagen.png"), \
             patch.object(salida_raid_salio, "canal", side_effect=lambda bot, id_: destinos[id_]), \
             patch.object(salida_raid_salio, "enviar_a_canal", side_effect=enviar):
            await asyncio.gather(*(
                salida_raid_salio.publicar(None, "Demon Falston", "2", clave="raid|salio")
                for _ in range(3)
            ))
        self.assertEqual(enviados, [1, 2])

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
        self.assertCountEqual(enviados, [1, 2, 3])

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
        self.assertCountEqual(enviados, [1, 2, 3])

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
        terminar = asyncio.Event()

        async def mantener_activo(*args):
            await terminar.wait()

        with patch.object(salida_raid_salio, "_MONITOREO_SALIO_INICIADO", False), \
             patch.object(salida_raid_salio, "servicio_publicar_raids_salio", side_effect=mantener_activo) as servicio:
            primera = asyncio.create_task(salida_raid_salio.iniciar_monitoreo_permanente_salio(bot))
            await asyncio.sleep(0)
            await salida_raid_salio.iniciar_monitoreo_permanente_salio(bot)
            terminar.set()
            await primera
        servicio.assert_awaited_once()

    async def test_aviso_antes_no_se_repite_tras_reinicio(self):
        ahora = datetime(2026, 12, 9, 17, 0, tzinfo=salida_raid.ZONA_ARGENTINA)
        item = {"nombre": "Demon Falston", "datetime": ahora + timedelta(minutes=10)}
        with patch.object(salida_raid, "buscar_antes", return_value="imagen.png"), \
             patch.object(salida_raid, "enviar_archivo_canales", new_callable=AsyncMock) as enviar:
            await salida_raid.procesar_un_raid_publicar_antes(
                self.canales[0], None, item, "raid_60_plus", ahora,
            )
            salida_raid.MEMORIA_PUBLICAR_RAIDS_ANTES.clear()
            with patch.object(salida_raid, "registro_anuncios", RegistroAnuncios(self.ruta_registro)):
                await salida_raid.procesar_un_raid_publicar_antes(
                    self.canales[0], None, item, "raid_60_plus", ahora,
                )
        enviar.assert_awaited_once()

    async def test_aviso_antes_de_medianoche_para_raid_del_dia_siguiente(self):
        ahora = datetime(2026, 12, 9, 23, 55, tzinfo=salida_raid.ZONA_ARGENTINA)
        item = {"nombre": "Demon Falston", "datetime": ahora + timedelta(minutes=10)}
        with patch.object(salida_raid, "buscar_antes", return_value="imagen.png"), \
             patch.object(salida_raid, "enviar_archivo_canales", new_callable=AsyncMock) as enviar:
            await salida_raid.procesar_un_raid_publicar_antes(
                self.canales[0], None, item, "raid_60_plus", ahora,
            )
        enviar.assert_awaited_once()

    async def test_reset_conserva_segunda_salida_y_estado_epico(self):
        ahora = datetime(2026, 12, 10, 4, 0, tzinfo=salida_raid_salio.ZONA_ARGENTINA)
        inicio = ahora - timedelta(minutes=15)
        with patch.object(salida_raid_salio, "ULTIMO_RESET_DIA", None), \
             patch.object(salida_raid_salio, "ESTADO_ANTERIOR_VIVO_MUERTO", {"valakas": "vivo"}), \
             patch.object(salida_raid_salio, "MEMORIA_SALIDA_ESPECIALES", {"valakas": inicio}):
            salida_raid_salio.reset_memorias(ahora)
            self.assertEqual(salida_raid_salio.ESTADO_ANTERIOR_VIVO_MUERTO, {"valakas": "vivo"})
            self.assertEqual(salida_raid_salio.MEMORIA_SALIDA_ESPECIALES, {"valakas": inicio})

    async def test_salida_especial_reintenta_si_no_habia_destino(self):
        ahora = datetime(2026, 12, 9, 17, 0, tzinfo=salida_raid_salio.ZONA_ARGENTINA)
        with patch.object(salida_raid_salio, "ESTADO_ANTERIOR_VIVO_MUERTO", {"baium": "muerto"}), \
             patch.object(salida_raid_salio, "MEMORIA_SALIDA_ESPECIALES", {}), \
             patch.object(salida_raid_salio, "publicar", side_effect=[False, True]) as publicar:
            item = {"nombre": "Baium", "estado": "VIVO"}
            await salida_raid_salio.procesar_especial_vivo_muerto(None, item, "vivo_o_muerto", ahora)
            await salida_raid_salio.procesar_especial_vivo_muerto(None, item, "vivo_o_muerto", ahora)
        self.assertEqual(publicar.await_count, 2)

    async def test_cancelar_monitor_cancela_ambos_servicios_raids(self):
        bot = SimpleNamespace(wait_until_ready=AsyncMock())
        iniciados = asyncio.Event()
        cuenta = 0
        finalizados = []

        async def servicio(bot, ruta):
            nonlocal cuenta
            cuenta += 1
            if cuenta == 2:
                iniciados.set()
            try:
                await asyncio.Event().wait()
            finally:
                finalizados.append(True)

        with patch.object(salida_raid, "_MONITOREO_RAIDS_INICIADO", False), \
             patch.object(salida_raid, "servicio_publicar_raids", side_effect=servicio), \
             patch.object(salida_raid, "servicio_publicar_raids_antes", side_effect=servicio):
            tarea = asyncio.create_task(salida_raid.iniciar_monitoreo_permanente_raids(bot))
            await iniciados.wait()
            tarea.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await tarea
            self.assertFalse(salida_raid._MONITOREO_RAIDS_INICIADO)
        self.assertEqual(len(finalizados), 2)

    async def test_avisos_no_se_triplican_durante_ocho_dias(self):
        inicio = datetime(2026, 12, 9, 17, 0, tzinfo=salida_raid.ZONA_ARGENTINA)
        destinos = {1: self.canales[0], 1556552846168821832: self.canales[1]}

        async def enviar(*args):
            await asyncio.sleep(0)

        with patch.object(salida_raid, "ULTIMO_RESET_DIA", None), \
             patch.object(salida_raid_salio, "ULTIMO_RESET_DIA", None), \
             patch.object(salida_raid_salio, "MEMORIA_SALIDA_ESPECIALES", {}), \
             patch.object(salida_raid, "buscar_antes", return_value="imagen.png"), \
             patch.object(salida_raid, "enviar_archivo_canales", side_effect=enviar) as antes, \
             patch.object(salida_raid_salio.config, "ENVIAR_MENSAJE_CHANNEL_ID", 1), \
             patch.object(salida_raid_salio, "plantilla", return_value="imagen.png"), \
             patch.object(salida_raid_salio, "canal", side_effect=lambda bot, id_: destinos[id_]), \
             patch.object(salida_raid_salio, "enviar_a_canal", side_effect=enviar) as salio:
            for dia in range(8):
                ahora = inicio + timedelta(days=dia)
                salida_raid.reset_memorias(ahora)
                salida_raid_salio.reset_memorias(ahora)
                item = {"nombre": "Demon Falston", "datetime": ahora + timedelta(minutes=10)}
                await asyncio.gather(*(
                    salida_raid.procesar_un_raid_publicar_antes(
                        self.canales[0], None, item, "raid_60_plus", ahora, [self.canales[1]],
                    ) for _ in range(3)
                ))
                await asyncio.gather(*(
                    salida_raid_salio.publicar(
                        None, "Demon Falston", "2", clave=f"raid|{ahora.isoformat()}|salio",
                    ) for _ in range(3)
                ))
                self.assertEqual(antes.await_count, (dia + 1) * 2)
                self.assertEqual(salio.await_count, (dia + 1) * 2)

    async def test_salio_de_antes_de_medianoche_se_publica_en_su_ventana(self):
        ahora = datetime(2026, 12, 10, 0, 1, tzinfo=salida_raid_salio.ZONA_ARGENTINA)
        item = {"nombre": "Demon Falston", "datetime": ahora - timedelta(minutes=2)}
        with patch.object(salida_raid_salio, "publicar", new_callable=AsyncMock) as publicar:
            await salida_raid_salio.procesar_por_hora(None, item, "raid_60_plus", ahora)
        publicar.assert_awaited_once()

    async def test_datetime_extremo_no_provoca_desbordamiento_en_avisos(self):
        ahora = datetime(2026, 12, 9, 10, 0, tzinfo=salida_raid.ZONA_ARGENTINA)
        for fecha in (datetime.min, datetime.max):
            item = {"nombre": "Valakas", "datetime": fecha}
            self.assertIsNone(salida_raid.obtener_datetime(item))
            self.assertIsNone(salida_raid_salio.obtener_datetime(item))
            await salida_raid.procesar_un_raid_publicar(self.canales, item, "raid_60_plus", ahora)

if __name__ == "__main__":
    unittest.main()
