"""Originales y vistas previas, guardados por su SHA-256. Nunca se sobrescriben."""
import os
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO, Protocol


class Almacen(Protocol):
    def guardar(self, sha256: str, origen: Path) -> None: ...

    def descargar(self, sha256: str, destino: Path) -> None: ...

    def abrir(self, sha256: str) -> BinaryIO: ...


class AlmacenLocal:
    def __init__(self, carpeta: Path):
        self.carpeta = Path(carpeta)

    def _ruta(self, sha256: str) -> Path:
        return self.carpeta / sha256[:2] / sha256

    def guardar(self, sha256: str, origen: Path) -> None:
        ruta = self._ruta(sha256)
        if ruta.exists():
            return
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=ruta.parent, delete=False) as tmp, open(origen, "rb") as f:
            shutil.copyfileobj(f, tmp)
        os.chmod(tmp.name, 0o440)
        os.replace(tmp.name, ruta)

    def descargar(self, sha256: str, destino: Path) -> None:
        shutil.copyfile(self._ruta(sha256), destino)

    def abrir(self, sha256: str) -> BinaryIO:
        return open(self._ruta(sha256), "rb")


class AlmacenS3:
    def __init__(self, bucket: str, **cliente):
        import boto3  # solo hace falta con bucket
        self.bucket, self.s3 = bucket, boto3.client("s3", **cliente)

    def _existe(self, sha256: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.s3.head_object(Bucket=self.bucket, Key=f"originales/{sha256}")
            return True
        except ClientError as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return False
            raise

    def guardar(self, sha256: str, origen: Path) -> None:
        if not self._existe(sha256):
            self.s3.upload_file(str(origen), self.bucket, f"originales/{sha256}")

    def descargar(self, sha256: str, destino: Path) -> None:
        self.s3.download_file(self.bucket, f"originales/{sha256}", str(destino))

    def abrir(self, sha256: str) -> BinaryIO:
        return self.s3.get_object(Bucket=self.bucket, Key=f"originales/{sha256}")["Body"]
