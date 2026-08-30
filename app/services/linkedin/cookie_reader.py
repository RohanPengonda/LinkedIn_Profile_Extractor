"""
Reads li_at and JSESSIONID cookies directly from Chrome/Edge/Brave on Windows.
Uses DPAPI or AES-GCM (v10/v11) decryption depending on the browser's encryption method.
"""
import base64
import ctypes
import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile

logger = logging.getLogger(__name__)

_LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")

# Cookie auto-reading is only supported on Windows
if sys.platform != "win32":
    def read_linkedin_cookies_from_browser():
        return None, None
else:
    _BROWSER_COOKIE_PATHS = [
        _LOCAL + r"\Google\Chrome\User Data\Default\Network\Cookies",
        _LOCAL + r"\Google\Chrome\User Data\Default\Cookies",
        _LOCAL + r"\Microsoft\Edge\User Data\Default\Network\Cookies",
        _LOCAL + r"\Microsoft\Edge\User Data\Default\Cookies",
        _LOCAL + r"\BraveSoftware\Brave-Browser\User Data\Default\Network\Cookies",
        _LOCAL + r"\BraveSoftware\Brave-Browser\User Data\Default\Cookies",
    ]

    _BROWSER_LOCAL_STATE_PATHS = [
        _LOCAL + r"\Google\Chrome\User Data\Local State",
        _LOCAL + r"\Microsoft\Edge\User Data\Local State",
        _LOCAL + r"\BraveSoftware\Brave-Browser\User Data\Local State",
    ]

    def _dpapi_unprotect(blob: bytes) -> bytes:
        try:
            import win32crypt  # type: ignore
            return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1]
        except ImportError:
            pass

        class _DataBlob(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.c_void_p)]

        buffer = ctypes.create_string_buffer(blob)
        blob_in = _DataBlob(len(blob), ctypes.cast(buffer, ctypes.c_void_p))
        blob_out = _DataBlob()
        if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        ):
            raise RuntimeError("CryptUnprotectData failed")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(blob_out.pbData)

    def _copy_locked_file(src: str, dst: str) -> bool:
        """Copies a file locked by Chrome using win32file with FILE_SHARE_READ|WRITE|DELETE."""
        try:
            import win32file, win32con  # type: ignore
            GENERIC_READ = 0x80000000
            FILE_SHARE_ALL = win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE
            handle = win32file.CreateFile(
                src, GENERIC_READ, FILE_SHARE_ALL, None,
                win32con.OPEN_EXISTING, win32con.FILE_ATTRIBUTE_NORMAL, None
            )
            chunks = []
            while True:
                _, chunk = win32file.ReadFile(handle, 1024 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
            win32file.CloseHandle(handle)
            with open(dst, "wb") as f:
                f.write(b"".join(chunks))
            return True
        except Exception as e:
            logger.warning(f"[cookie_reader] win32file copy failed: {e}")
            return False

    def _get_encryption_key(local_state_path: str) -> bytes | None:
        try:
            with open(local_state_path, "r", encoding="utf-8") as f:
                local_state = json.load(f)
            encrypted_key_b64 = local_state["os_crypt"]["encrypted_key"]
            encrypted_key = base64.b64decode(encrypted_key_b64)[5:]  # strip DPAPI prefix
            return _dpapi_unprotect(encrypted_key)
        except Exception as e:
            logger.warning(f"[cookie_reader] Failed to get AES key from {local_state_path}: {e}")
            return None

    def _decrypt_value(encrypted_value: bytes, aes_key: bytes | None) -> str | None:
        try:
            if encrypted_value[:3] in (b"v10", b"v11"):
                if aes_key is None:
                    logger.warning("[cookie_reader] AES key is None, cannot decrypt v10/v11 cookie")
                    return None
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                nonce = encrypted_value[3:15]
                ciphertext = encrypted_value[15:]
                return AESGCM(aes_key).decrypt(nonce, ciphertext, None).decode("utf-8")
            else:
                return _dpapi_unprotect(encrypted_value).decode("utf-8")
        except Exception as e:
            logger.warning(f"[cookie_reader] Decryption failed: {e}")
            return None

    def read_linkedin_cookies_from_browser() -> tuple[str | None, str | None]:
        """Returns (li_at, jsessionid) read from the first browser DB that has them."""
        found_any_db = False
        for i, cookie_path in enumerate(_BROWSER_COOKIE_PATHS):
            if not os.path.exists(cookie_path):
                continue

            found_any_db = True
            logger.info(f"[cookie_reader] Trying cookie DB: {cookie_path}")
            local_state_path = _BROWSER_LOCAL_STATE_PATHS[i // 2]
            aes_key = _get_encryption_key(local_state_path) if os.path.exists(local_state_path) else None

            tmp = tempfile.mktemp(suffix=".db")
            try:
                # Try direct copy first (works for Edge/Brave); fall back to win32file for locked Chrome DB
                try:
                    shutil.copy2(cookie_path, tmp)
                except Exception:
                    if not _copy_locked_file(cookie_path, tmp):
                        logger.warning(f"[cookie_reader] Could not copy DB: {cookie_path}")
                        continue

                conn = sqlite3.connect(tmp)
                cursor = conn.execute(
                    "SELECT name, encrypted_value FROM cookies "
                    "WHERE host_key LIKE '%linkedin.com' AND name IN ('li_at', 'JSESSIONID')"
                )
                rows = cursor.fetchall()
                conn.close()
                logger.info(f"[cookie_reader] Found {len(rows)} LinkedIn cookie row(s) in DB")
            except Exception as e:
                logger.warning(f"[cookie_reader] Failed to read cookie DB at {cookie_path}: {e}")
                continue
            finally:
                try:
                    os.remove(tmp)
                except Exception:
                    pass

            li_at = None
            jsessionid = None
            for name, enc_val in rows:
                value = _decrypt_value(enc_val, aes_key)
                if value:
                    if name == "li_at":
                        li_at = value
                    elif name == "JSESSIONID":
                        jsessionid = value
                else:
                    logger.warning(f"[cookie_reader] Could not decrypt cookie: {name}")

            if li_at:
                logger.info(f"[cookie_reader] Successfully read li_at from {cookie_path}")
                return li_at, jsessionid

        if not found_any_db:
            logger.warning("[cookie_reader] No browser cookie DB files found on disk")
        else:
            logger.warning(
                "[cookie_reader] Could not auto-read li_at. "
                "Either log into LinkedIn in Microsoft Edge, or set LINKEDIN_LI_AT in .env"
            )
        return None, None