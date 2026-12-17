import asyncio
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def ruta_datos(nombre):
    """BOT_DATA_DIR permite guardar el estado en un volumen persistente de Railway."""
    directorio = Path(os.getenv("BOT_DATA_DIR", "."))
    directorio.mkdir(parents=True, exist_ok=True)
    return directorio / nombre


def guardar_json_atomico(ruta, datos):
    """Reemplaza el JSON solo despues de escribirlo por completo."""
    ruta = Path(ruta)
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=ruta.parent, delete=False,
        ) as archivo:
            temporal = Path(archivo.name)
            json.dump(datos, archivo, ensure_ascii=False, indent=2)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(temporal, ruta)
    finally:
        if temporal is not None and temporal.exists():
            temporal.unlink()


class RegistroAnuncios:
    """Deduplicacion por anuncio y canal; el lock cubre comprobar, enviar y registrar."""

    def __init__(self, ruta):
        self.ruta = Path(ruta)
        self.lock = asyncio.Lock()
        self.datos: dict[str, str] | None = None

    def _cargar(self) -> dict[str, str]:
        if self.datos is not None:
            return self.datos
        if not self.ruta.exists():
            self.datos = {}
            return self.datos
        with self.ruta.open(encoding="utf-8") as archivo:
            datos = json.load(archivo)
        if not isinstance(datos, dict):
            raise ValueError(f"Registro de anuncios invalido: {self.ruta}")
        for clave, fecha in datos.items():
            if not isinstance(clave, str) or not isinstance(fecha, str):
                raise ValueError(f"Registro de anuncios invalido: {self.ruta}")
            if datetime.fromisoformat(fecha).tzinfo is None:
                raise ValueError(f"Fecha sin zona en el registro de anuncios: {self.ruta}")
        self.datos = datos
        return datos

    def enviado(self, tipo, clave, canal_id):
        datos = self._cargar()
        return f"{tipo}|{clave}|{canal_id}" in datos

    def registrar(self, tipo, clave, canal_id):
        datos = self._cargar()
        ahora = datetime.now(timezone.utc)
        limite = ahora - timedelta(days=8)
        self.datos = {
            k: v for k, v in datos.items()
            if datetime.fromisoformat(v) >= limite
        }
        self.datos[f"{tipo}|{clave}|{canal_id}"] = ahora.isoformat()
        guardar_json_atomico(self.ruta, self.datos)


registro_anuncios = RegistroAnuncios(ruta_datos("anuncios_estado.json"))
