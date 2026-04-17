# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
"""
---
<(META)>:
        docid:
        name: pycurity
        description: >
                Senbot tool wrapping the pycurity security library.
                Covers: key-store, encryption, hashing, entity extraction,
                validation, memory inspection, and SSH/sync utilities.
        version: 0.1.0.0.0.0
        authority: filesystem
        security: seclvl2
        <(WT)>: -32
"""

# -*- coding: utf-8 -*
# ======================================Standard Library Modules======================================================||
from os.path import dirname, join
from pathlib import Path
from typing import Any, Dict, Optional
from loguru import logger

# ======================================Solutions Brewer Library Modules==============================================||
from xskillaber.tools.base import Tool

# ====================================================================================================================||
here = join(dirname(__file__), "")


class PycurityTool(Tool):
    """
    Security utility tool powered by the pycurity library.

    Capabilities:
    - keystore: get/set/delete secrets via encrypted SQLite keystore (PyKeyStore)
    - encrypt / decrypt: AES-GCM, Fernet, RSA, password-based symmetric encryption
    - hash: text hashing, function integrity hashing, base64 encode/decode
    - keygen: generate RSA, Fernet, AES, Keccak/SHA3 key pairs
    - extract: NLP entity extraction (person, company, location, URL, phone, postal)
    - validate: email, phone, password strength, PIN, postal address
    - memory: ASLR check, memory layout inspection
    - ssh: port-forward via SSH config alias, rsync-style sync
    """

    def __init__(self, workspace: Optional[Path] = None):
        super().__init__()
        self._workspace = workspace or Path.home() / ".senbot"
        self._keystore = None  # lazy-init to avoid passphrase prompt at startup

    def _get_keystore(self):
        """Lazy-initialise PyKeyStore using workspace-derived paths."""
        if self._keystore is None:
            try:
                from pycurity.pykey import PyKeyStore

                db_path = str(self._workspace / "pycurity" / "keystore.db")
                salt_path = str(self._workspace / "pycurity" / "keystore.salt")
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
                self._keystore = PyKeyStore(db_path=db_path, salt_path=salt_path)
            except Exception as e:
                raise RuntimeError(f"Failed to initialise PyKeyStore: {e}")
        return self._keystore

    @property
    def name(self) -> str:
        return "pycurity"

    @property
    def description(self) -> str:
        return (
            "Security utility tool. Actions: "
            "keystore_get, keystore_set, keystore_delete, "
            "encrypt_aes, decrypt_aes, encrypt_fernet, decrypt_fernet, encrypt_rsa, decrypt_rsa, "
            "encrypt_password, decrypt_password, "
            "hash_text, hash_password, verify_password, "
            "keygen_rsa, keygen_fernet, keygen_aes, keygen_keccak, keygen_sha3, "
            "extract_person, extract_company, extract_location, extract_url, extract_phone, extract_postal, "
            "validate_email, validate_phone, validate_password, validate_pin, validate_postal, "
            "memory_check_aslr, memory_layout, "
            "ssh_forward, ssh_sync."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "keystore_get",
                        "keystore_set",
                        "keystore_delete",
                        "encrypt_aes",
                        "decrypt_aes",
                        "encrypt_fernet",
                        "decrypt_fernet",
                        "encrypt_rsa",
                        "decrypt_rsa",
                        "encrypt_password",
                        "decrypt_password",
                        "hash_text",
                        "hash_password",
                        "verify_password",
                        "keygen_rsa",
                        "keygen_fernet",
                        "keygen_aes",
                        "keygen_keccak",
                        "keygen_sha3",
                        "extract_person",
                        "extract_company",
                        "extract_location",
                        "extract_url",
                        "extract_phone",
                        "extract_postal",
                        "validate_email",
                        "validate_phone",
                        "validate_password",
                        "validate_pin",
                        "validate_postal",
                        "memory_check_aslr",
                        "memory_layout",
                        "ssh_forward",
                        "ssh_sync",
                    ],
                    "description": "Security action to perform.",
                },
                "service": {
                    "type": "string",
                    "description": "Keystore service/key name.",
                },
                "value": {
                    "type": "string",
                    "description": "Value to store or encrypt/decrypt.",
                },
                "key": {
                    "type": "string",
                    "description": "Encryption key (hex, base64, or PEM string).",
                },
                "nonce": {"type": "string", "description": "AES nonce (hex string)."},
                "auth_tag": {
                    "type": "string",
                    "description": "AES auth tag (hex string).",
                },
                "password": {
                    "type": "string",
                    "description": "Password for password-based encryption or hashing.",
                },
                "salt": {
                    "type": "string",
                    "description": "Salt for password-based operations (hex string).",
                },
                "public_pem": {
                    "type": "string",
                    "description": "RSA public key PEM string.",
                },
                "private_pem": {
                    "type": "string",
                    "description": "RSA private key PEM string.",
                },
                "text": {
                    "type": "string",
                    "description": "Text to extract entities from or validate.",
                },
                "hash_value": {
                    "type": "string",
                    "description": "Hash to verify against.",
                },
                "keysize": {
                    "type": "integer",
                    "description": "Key size in bits/bytes (default varies by action).",
                },
                "device": {
                    "type": "string",
                    "description": "SSH config alias for ssh_forward/ssh_sync.",
                },
                "user": {"type": "string", "description": "SSH username."},
                "ip": {"type": "string", "description": "Remote IP address."},
                "localport": {
                    "type": "integer",
                    "description": "Local port for SSH forward.",
                },
                "remoteport": {
                    "type": "integer",
                    "description": "Remote port for SSH forward.",
                },
                "frm": {"type": "string", "description": "Source path for ssh_sync."},
                "to": {
                    "type": "string",
                    "description": "Destination path for ssh_sync.",
                },
                "locale": {
                    "type": "string",
                    "description": "Locale for postal validation (default: unitedstatesofamerica).",
                },
            },
            "required": ["action"],
        }

    async def execute(self, action: str, **kwargs: Any) -> str:
        try:
            return await self._dispatch(action, **kwargs)
        except Exception as e:
            logger.error(f"PycurityTool error [{action}]: {e}")
            return f"❌ pycurity error: {e}"

    async def _dispatch(self, action: str, **kw) -> str:
        # ── Keystore ──────────────────────────────────────────────────────────
        if action == "keystore_get":
            ks = self._get_keystore()
            val = ks.get(kw["service"])
            return (
                val
                if val is not None
                else f"No key found for service '{kw['service']}'"
            )

        if action == "keystore_set":
            ks = self._get_keystore()
            ks.set(kw["service"], kw["value"])
            return f"✅ Key stored for service '{kw['service']}'"

        if action == "keystore_delete":
            ks = self._get_keystore()
            ks.delete(kw["service"])
            return f"✅ Key deleted for service '{kw['service']}'"

        # ── AES encryption ────────────────────────────────────────────────────
        if action == "encrypt_aes":
            from pycurity.pycrypt import encrypt_aes, create_symmetric_aes_key

            key_raw = kw.get("key")
            key = bytes.fromhex(key_raw) if key_raw else create_symmetric_aes_key()
            ct, nonce, tag = encrypt_aes(kw["value"], key)
            return (
                f"ciphertext: {ct.hex()}\n"
                f"nonce: {nonce.hex()}\n"
                f"auth_tag: {tag.hex()}\n"
                f"key: {key.hex()}"
            )

        if action == "decrypt_aes":
            from pycurity.pycrypt import decrypt_aes

            result = decrypt_aes(
                bytes.fromhex(kw["value"]),
                bytes.fromhex(kw["nonce"]),
                bytes.fromhex(kw["auth_tag"]),
                bytes.fromhex(kw["key"]),
            )
            return result

        # ── Fernet encryption ─────────────────────────────────────────────────
        if action == "encrypt_fernet":
            from pycurity.pycrypt import encrypt_fernet, create_private_fernet_key

            key = kw.get("key") or create_private_fernet_key().decode()
            ct = encrypt_fernet(
                kw["value"], key.encode() if isinstance(key, str) else key
            )
            return f"ciphertext: {ct.decode()}\nkey: {key if isinstance(key, str) else key.decode()}"

        if action == "decrypt_fernet":
            from pycurity.pycrypt import decrypt_fernet

            result = decrypt_fernet(kw["value"].encode(), kw["key"].encode())
            return result.decode() if isinstance(result, bytes) else result

        # ── RSA encryption ────────────────────────────────────────────────────
        if action == "encrypt_rsa":
            from pycurity.pycrypt import encrypt_rsa

            ct = encrypt_rsa(kw["value"], kw["public_pem"])
            return ct.hex() if isinstance(ct, bytes) else str(ct)

        if action == "decrypt_rsa":
            from pycurity.pycrypt import decrypt_rsa

            result = decrypt_rsa(bytes.fromhex(kw["value"]), kw["private_pem"])
            return result

        # ── Password-based encryption ─────────────────────────────────────────
        if action == "encrypt_password":
            from pycurity.pycrypt import encrypt_password

            ct = encrypt_password(kw["value"], kw["password"], kw["salt"])
            return ct.hex() if isinstance(ct, bytes) else str(ct)

        if action == "decrypt_password":
            from pycurity.pycrypt import decrypt_password

            result = decrypt_password(
                bytes.fromhex(kw["value"]), kw["password"], kw["salt"]
            )
            return result.decode() if isinstance(result, bytes) else str(result)

        # ── Hashing ───────────────────────────────────────────────────────────
        if action == "hash_text":
            from pycurity.pyhash import text_hashing_function

            h = text_hashing_function(kw["text"])
            return str(h)

        if action == "hash_password":
            from pycurity.pycrypt import hash_password

            return hash_password(kw["password"]).decode()

        if action == "verify_password":
            import bcrypt

            result = bcrypt.checkpw(kw["password"].encode(), kw["hash_value"].encode())
            return "✅ Password matches" if result else "❌ Password does not match"

        # ── Key generation ────────────────────────────────────────────────────
        if action == "keygen_rsa":
            from pycurity.pycrypt import create_public_private_rsa_keys

            keysize = kw.get("keysize", 4096)
            pub, priv = create_public_private_rsa_keys(keysize=keysize)
            return f"public_pem:\n{pub.decode()}\nprivate_pem:\n{priv.decode()}"

        if action == "keygen_fernet":
            from pycurity.pycrypt import create_private_fernet_key

            key = create_private_fernet_key()
            return key.decode()

        if action == "keygen_aes":
            from pycurity.pycrypt import create_symmetric_aes_key

            keysize = kw.get("keysize", 32)
            key = create_symmetric_aes_key(keysize=keysize)
            return key.hex()

        if action == "keygen_keccak":
            from pycurity.pycrypt import create_public_private_keccak_keys

            pub, priv = create_public_private_keccak_keys()
            return f"public: {pub}\nprivate: {priv}"

        if action == "keygen_sha3":
            from pycurity.pycrypt import create_public_private_sha3_keys

            pub, priv = create_public_private_sha3_keys()
            return f"public: {pub}\nprivate: {priv}"

        # ── Entity extraction ─────────────────────────────────────────────────
        if action == "extract_person":
            from pycurity.pymatch import extract_name_person

            return str(extract_name_person(kw["text"]))

        if action == "extract_company":
            from pycurity.pymatch import extract_name_company

            return str(extract_name_company(kw["text"]))

        if action == "extract_location":
            from pycurity.pymatch import extract_name_location

            return str(extract_name_location(kw["text"]))

        if action == "extract_url":
            from pycurity.pymatch import extract_urls

            return str(extract_urls(kw["text"]))

        if action == "extract_phone":
            from pycurity.pymatch import extract_address_phone

            return str(extract_address_phone(kw["text"]))

        if action == "extract_postal":
            from pycurity.pymatch import extract_address_postal

            return str(extract_address_postal(kw["text"]))

        # ── Validation ────────────────────────────────────────────────────────
        if action == "validate_email":
            from pycurity.pyvalid import validate_email_address

            result = validate_email_address(kw["text"])
            return "✅ Valid email" if result else "❌ Invalid email"

        if action == "validate_phone":
            from pycurity.pyvalid import validate_phone_number

            result = validate_phone_number(kw["text"])
            return "✅ Valid phone" if result else "❌ Invalid phone"

        if action == "validate_password":
            from pycurity.pyvalid import validate_password_strength

            result = validate_password_strength(kw["text"])
            return str(result)

        if action == "validate_pin":
            from pycurity.pyvalid import validate_pin

            num = kw.get("keysize", 4)
            result = validate_pin(kw["text"], num=num)
            return "✅ Valid PIN" if result else "❌ Invalid PIN"

        if action == "validate_postal":
            from pycurity.pyvalid import validate_postal_address

            locale = kw.get("locale", "unitedstatesofamerica")
            result = validate_postal_address(kw["text"], locale=locale)
            return "✅ Valid postal address" if result else "❌ Invalid postal address"

        # ── Memory inspection ─────────────────────────────────────────────────
        if action == "memory_check_aslr":
            from pycurity.pymem import check_aslr

            result = check_aslr()
            return str(result)

        if action == "memory_layout":
            from pycurity.pymem import show_memory_layout

            result = show_memory_layout()
            return str(result) if result else "Memory layout displayed (check stdout)."

        # ── SSH / sync ────────────────────────────────────────────────────────
        if action == "ssh_forward":
            from pycurity.pyvice import portForward

            result = portForward(
                device=kw["device"],
                user=kw["user"],
                ip=kw["ip"],
                localport=kw["localport"],
                remoteport=kw["remoteport"],
            )
            return str(result)

        if action == "ssh_sync":
            from pycurity.pyvice import sync

            result = sync(kw["frm"], kw["to"])
            return str(result) if result else "✅ Sync complete."

        return f"❌ Unknown action: {action}"


# ====================================================================================================================||

# @@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@||
