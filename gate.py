"""Пароль на личный кабинет — общий код генератора и браузера.

Задача. Ссылка на объект может утечь: клиент перешлёт её знакомому, она
попадёт в чужой мессенджер. По одной только ссылке кабинет открывать
нельзя — иначе вместе с ней утекут адрес стройки, сметы и фото.

Что делает модуль. Страница собирается в два слоя:

  * оболочка — то, что видит любой, кто открыл ссылку: запрос пароля.
    В ней нет ни одной строки об объекте;
  * содержимое — готовая страница целиком, зашифрованная паролем.
    Лежит в оболочке нечитаемым блоком base64.

Без пароля содержимое не расшифровать: ключ выводится из пароля и токена
объекта 200 000 итерациями PBKDF2. Медиафайлы (фото, документы) тоже
уезжают в закрытую папку z/<hex>/ — их адреса есть только внутри
зашифрованного содержимого, поэтому угадать папку нельзя.

Шифр. Взят минимальный набор из стандартной библиотеки Python и из
WebCrypto — оба обязаны считать одно и то же побайтово:

    ключ   = PBKDF2-HMAC-SHA256(пароль, соль=токен, 200000, 32 байта)
    enc    = HMAC-SHA256(ключ, "enc")
    mac    = HMAC-SHA256(ключ, "mac")
    поток  = HMAC-SHA256(enc, nonce || счётчик)  — по 32 байта на блок
    шифр   = текст XOR поток
    метка  = HMAC-SHA256(mac, nonce || шифр)[:16]
    блок   = base64(nonce || шифр || метка)

Это схема encrypt-then-MAC на потоковом шифре из HMAC (тот же приём, что
в HKDF и в SP 800-108). Она не заменяет TLS: трафик обязан идти по HTTPS.
Пароль защищает от «переслал ссылку дальше», а не от прослушивания сети.

Почему не готовый AES-GCM: в стандартной библиотеке Python его нет, а
тянуть cryptography ради одного блока не хочется — оператор ставит
проект одной командой pip install.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

GATE_ROUNDS = 200_000        # итераций PBKDF2; столько же считает браузер
KEY_LEN = 32                 # длина ключа PBKDF2
NONCE_LEN = 16               # одноразовый номер на каждую сборку
TAG_LEN = 16                 # длина метки подлинности

PRIVATE_DIRNAME = "z"        # короткое имя: ссылки короче, смысла в нём нет
PRIVATE_PREFIX = f"{PRIVATE_DIRNAME}/"

_ENC_LABEL = b"enc"
_MAC_LABEL = b"mac"
_DIR_LABEL = b"dir"


def derive_key(password: str, token: str, rounds: int = GATE_ROUNDS) -> bytes:
    """Ключ из пароля. Соль — токен объекта: у каждого клиента свой ключ,
    поэтому одинаковый пароль у двух объектов даёт разные папки."""
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), token.encode("utf-8"),
        rounds, dklen=KEY_LEN)


def subkey(key: bytes, label: bytes) -> bytes:
    """Подключ для конкретной задачи: шифрование, метка, имя папки.

    Один ключ на всё — плохая привычка: из подключей разные задачи не
    могут помешать друг другу.
    """
    return hmac.new(key, label, hashlib.sha256).digest()


def keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    """Поток гаммы: HMAC(enc, nonce || счётчик) нужной длины."""
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hmac.new(enc_key, nonce + counter.to_bytes(4, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return bytes(out[:length])


def private_dir_name(password: str, token: str,
                     rounds: int = GATE_ROUNDS) -> str:
    """Папка медиафайлов внутри собранного объекта: z/<hex>/.

    Имя выводится из пароля, поэтому смена пароля переносит и папку:
    старые ссылки на фото перестают работать вместе со старым паролем.
    """
    key = derive_key(password, token, rounds)
    return f"{PRIVATE_PREFIX}{subkey(key, _DIR_LABEL)[:16].hex()}"


def encrypt(plaintext: str, password: str, token: str,
            rounds: int = GATE_ROUNDS) -> str:
    """Шифрует страницу целиком. Возвращает строку base64 для оболочки."""
    key = derive_key(password, token, rounds)
    enc_key = subkey(key, _ENC_LABEL)
    mac_key = subkey(key, _MAC_LABEL)

    nonce = secrets.token_bytes(NONCE_LEN)
    data = plaintext.encode("utf-8")
    stream = keystream(enc_key, nonce, len(data))
    cipher = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()[:TAG_LEN]
    return base64.b64encode(nonce + cipher + tag).decode("ascii")


def decrypt(payload: str, password: str, token: str,
            rounds: int = GATE_ROUNDS) -> str:
    """Обратная операция. Нужна проверкам: они сверяют, что в собранной
    странице лежит ровно тот HTML, который собрал генератор."""
    key = derive_key(password, token, rounds)
    enc_key = subkey(key, _ENC_LABEL)
    mac_key = subkey(key, _MAC_LABEL)

    raw = base64.b64decode(payload)
    nonce = raw[:NONCE_LEN]
    tag = raw[-TAG_LEN:]
    cipher = raw[NONCE_LEN:-TAG_LEN]

    expected = hmac.new(mac_key, nonce + cipher,
                        hashlib.sha256).digest()[:TAG_LEN]
    if not hmac.compare_digest(tag, expected):
        raise ValueError("пароль не подходит: метка подлинности не совпала")

    stream = keystream(enc_key, nonce, len(cipher))
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")
