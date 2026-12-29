"""Kleine client voor Samsung IP Remote (JSON-RPC over HTTPS, poort 1516)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import ssl
from typing import Any

import aiohttp

from .const import POORT

_LOGGER = logging.getLogger(__name__)

# Zonder beide headers geven sommige tv's een lege HTTP 400.
HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}
TIMEOUT = 6
AAN_TIMEOUT = 20
# De tv geeft een niet-beantwoorde vraag op het scherm na ongeveer een minuut op.
KOPPEL_TIMEOUT = 75
# -32010: geweigerd of ongeldige sleutel. -32700: verouderde sleutel.
SLEUTEL_FOUTEN = (-32010, -32700)
# Een tv in stand-by geeft deze code soms terwijl hij wel aangaat.
NU_NIET = -32002


class TvFout(Exception):
    """De tv gaf een fout of een onbruikbaar antwoord."""

    def __init__(self, tekst: str, code: int | None = None) -> None:
        super().__init__(tekst)
        self.code = code


class TvOnbereikbaar(TvFout):
    """De tv is niet bereikbaar."""


class TvSleutelFout(TvFout):
    """De tv weigert de koppeling of de sleutel."""


def haal_vingerafdruk(host: str, poort: int) -> str:
    """Lees de SHA-256 van het certificaat van de tv (blokkerend)."""
    try:
        pem = ssl.get_server_certificate((host, poort), timeout=TIMEOUT)
    except OSError as fout:
        raise TvOnbereikbaar(str(fout)) from fout
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()


class SamsungTv:
    """Stuurt een opdracht tegelijk; accepteert alleen het bekende certificaat."""

    def __init__(
        self,
        sessie: aiohttp.ClientSession,
        host: str,
        vingerafdruk: str,
        sleutel: str | None = None,
        poort: int = POORT,
    ) -> None:
        self._sessie = sessie
        self._url = f"https://{host}:{poort}/"
        self._ssl = aiohttp.Fingerprint(bytes.fromhex(vingerafdruk))
        self._sleutel = sleutel
        self._slot = asyncio.Lock()

    async def koppel(self) -> str:
        """Laat de tv om toestemming vragen en geef de sleutel terug."""
        antwoord = await self._vraag("createAccessToken", None, KOPPEL_TIMEOUT)
        sleutel = antwoord.get("AccessToken")
        if not isinstance(sleutel, str) or not sleutel:
            # Alleen de veldnamen: de waarde kan een sleutel zijn.
            raise TvFout(f"Geen sleutel ontvangen, velden: {sorted(antwoord)}")
        self._sleutel = sleutel
        return sleutel

    async def lees_helderheid(self) -> int:
        """Lees de achtergrondverlichting (0-50)."""
        return self._waarde(await self._opdracht({}))

    async def zet_helderheid(self, waarde: int) -> None:
        """Stel de achtergrondverlichting in (0-50)."""
        await self._opdracht({"backlight": waarde})

    async def zet_aan(self) -> None:
        """Zet de tv aan vanuit stand-by."""
        try:
            await self._vraag(
                "powerControl",
                {"AccessToken": self._sleutel, "power": "powerOn"},
                AAN_TIMEOUT,
            )
        except TvFout as fout:
            if fout.code != NU_NIET:
                raise

    async def _opdracht(self, extra: dict[str, Any]) -> dict[str, Any]:
        return await self._vraag(
            "backlightControl", {"AccessToken": self._sleutel, **extra}, TIMEOUT
        )

    @staticmethod
    def _waarde(antwoord: dict[str, Any]) -> int:
        try:
            return int(antwoord["backlight"])
        except (KeyError, TypeError, ValueError) as fout:
            raise TvFout("Antwoord zonder helderheid") from fout

    async def _vraag(
        self, methode: str, params: dict[str, Any] | None, timeout: int
    ) -> dict[str, Any]:
        bericht: dict[str, Any] = {"jsonrpc": "2.0", "id": "1", "method": methode}
        if params is not None:
            bericht["params"] = params
        try:
            async with (
                self._slot,
                self._sessie.post(
                    self._url,
                    data=json.dumps(bericht),
                    headers=HEADERS,
                    ssl=self._ssl,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as reactie,
            ):
                status = reactie.status
                antwoord = json.loads(await reactie.text())
        except (aiohttp.ClientError, TimeoutError, OSError) as fout:
            raise TvOnbereikbaar(type(fout).__name__) from fout
        except ValueError as fout:
            raise TvFout(f"Onleesbaar antwoord, HTTP {status}") from fout
        if not isinstance(antwoord, dict):
            raise TvFout("Onverwacht antwoord")
        # Sommige tv's zetten de foutcode los in het antwoord.
        fout = antwoord.get("error") or (antwoord if "code" in antwoord else None)
        if fout:
            code = fout.get("code") if isinstance(fout, dict) else None
            uitleg = fout.get("message") if isinstance(fout, dict) else fout
            _LOGGER.debug("%s: HTTP %s, code %s, %s", methode, status, code, uitleg)
            if code in SLEUTEL_FOUTEN:
                raise TvSleutelFout(f"Code {code}: {uitleg}")
            raise TvFout(f"Code {code}: {uitleg}", code)
        resultaat = antwoord.get("result")
        return resultaat if isinstance(resultaat, dict) else {}
