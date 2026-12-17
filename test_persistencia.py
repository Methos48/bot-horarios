import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from persistencia import RegistroAnuncios, guardar_json_atomico


class PersistenciaTest(unittest.TestCase):
    def test_fallo_de_escritura_conserva_json_anterior(self):
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "jefes.json"
            guardar_json_atomico(ruta, {"raid": "anterior"})
            with patch("persistencia.json.dump", side_effect=OSError("disco lleno")):
                with self.assertRaises(OSError):
                    guardar_json_atomico(ruta, {"raid": "nuevo"})
            self.assertEqual(json.loads(ruta.read_text(encoding="utf-8")), {"raid": "anterior"})
            self.assertEqual(list(Path(directorio).iterdir()), [ruta])

    def test_registro_sobrevive_reinicio_y_distingue_canales(self):
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "anuncios.json"
            registro = RegistroAnuncios(ruta)
            registro.registrar("antes", "raid|2026-12-20|1", 1)
            reiniciado = RegistroAnuncios(ruta)
            self.assertTrue(reiniciado.enviado("antes", "raid|2026-12-20|1", 1))
            self.assertFalse(reiniciado.enviado("antes", "raid|2026-12-20|1", 2))
            self.assertFalse(reiniciado.enviado("salio", "raid|2026-12-20|1", 1))

    def test_registro_corrupto_no_se_ignora_ni_se_sobrescribe(self):
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "anuncios.json"
            ruta.write_text('{"mal":', encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                RegistroAnuncios(ruta).enviado("antes", "raid", 1)
            self.assertEqual(ruta.read_text(encoding="utf-8"), '{"mal":')
