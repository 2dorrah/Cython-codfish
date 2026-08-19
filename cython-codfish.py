#!/usr/bin/env python3

import hashlib
import json
import signal
import time
from dataclasses import dataclass, asdict
from pathlib import Path

from blake3 import blake3


# ============================================================
# CYTHAN CODFISH — UNIFIED PYTHON AUTOMATION
# ============================================================

NETWORK = "CYTHAN-CODFISH"
VERSION = "4.0"

CHAIN_FILE = Path("data/codfish/chain.json")

VECTOR_KEY = b"CYTHAN-CODFISH-VECTOR"

BLOCK_REWARD = 50
BLOCK_INTERVAL = 5

# Experimental local PoW difficulty.
DIFFICULTY_BYTES = 1

SCRYPT_N = 1024
SCRYPT_R = 1
SCRYPT_P = 1
SCRYPT_DKLEN = 32

RUNNING = True


# ============================================================
# CANONICAL ENCODING
# ============================================================

def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


# ============================================================
# CRYPTOGRAPHIC PRIMITIVES
# ============================================================

def blake3_256(data: bytes) -> bytes:
    return blake3(data).digest(length=32)


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def double_sha256(data: bytes) -> bytes:
    return sha256(sha256(data))


def scrypt_pow(data: bytes) -> bytes:
    return hashlib.scrypt(
        password=data,
        salt=data,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )


# ============================================================
# CYTHANIZE
# ============================================================

def cythanize(
    payload: bytes,
    previous: bytes = b"\x00" * 32,
) -> dict:

    vector = blake3_256(
        b"CYTHAN|VECTOR|" +
        VECTOR_KEY
    )

    state = blake3_256(
        b"CYTHAN|STATE|" +
        payload +
        previous +
        vector
    )

    hashed = double_sha256(
        b"CYTHAN|SHA256|" +
        state
    )

    pow_seed = scrypt_pow(
        b"CYTHAN|SCRYPT|" +
        hashed
    )

    commitment = blake3_256(
        b"CYTHAN|COMMITMENT|" +
        vector +
        state +
        hashed +
        pow_seed
    )

    return {
        "vector": vector.hex(),
        "state": state.hex(),
        "sha256": hashed.hex(),
        "scrypt": pow_seed.hex(),
        "commitment": commitment.hex(),
    }


# ============================================================
# BLOCK
# ============================================================

@dataclass
class Block:

    height: int
    timestamp: int
    previous_hash: str
    payload: dict
    cythan: dict
    nonce: int
    pow_hash: str
    block_hash: str


# ============================================================
# CHAIN
# ============================================================

class CodfishChain:

    def __init__(self):

        self.blocks = []

        CHAIN_FILE.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        if CHAIN_FILE.exists():

            self.load()

            if not self.validate():
                raise RuntimeError(
                    "stored chain failed validation"
                )

        else:

            self.create_genesis()

    @property
    def latest(self):
        return self.blocks[-1]

    # --------------------------------------------------------
    # GENESIS
    # --------------------------------------------------------

    def create_genesis(self):

        payload = {
            "type": "GENESIS",
            "network": NETWORK,
            "version": VERSION,
            "message": "CYTHAN CODFISH GENESIS",
        }

        weave = cythanize(
            canonical(payload)
        )

        previous = "00" * 32
        nonce = 0

        target = (
            b"\x00" *
            DIFFICULTY_BYTES
        )

        while True:

            header = canonical({
                "height": 0,
                "timestamp": 0,
                "previous_hash": previous,
                "payload": payload,
                "cythan": weave,
                "nonce": nonce,
            })

            pow_hash = scrypt_pow(header)

            if pow_hash.startswith(target):
                break

            nonce += 1

        block_hash = double_sha256(
            header + pow_hash
        ).hex()

        self.blocks = [
            Block(
                height=0,
                timestamp=0,
                previous_hash=previous,
                payload=payload,
                cythan=weave,
                nonce=nonce,
                pow_hash=pow_hash.hex(),
                block_hash=block_hash,
            )
        ]

        self.save()

    # --------------------------------------------------------
    # MINING
    # --------------------------------------------------------

    def mine(self):

        height = len(self.blocks)

        previous_hash = self.latest.block_hash

        previous_commitment = bytes.fromhex(
            self.latest.cythan["commitment"]
        )

        payload = {
            "type": "CYTHAN-BLOCK",
            "network": NETWORK,
            "height": height,
            "reward": BLOCK_REWARD,
            "timestamp": int(time.time()),
        }

        weave = cythanize(
            canonical(payload),
            previous_commitment,
        )

        target = (
            b"\x00" *
            DIFFICULTY_BYTES
        )

        nonce = 0
        started = time.time()

        print(
            f"\n[MINER] Mining block {height}"
        )

        while RUNNING:

            header = canonical({
                "height": height,
                "timestamp": payload["timestamp"],
                "previous_hash": previous_hash,
                "payload": payload,
                "cythan": weave,
                "nonce": nonce,
            })

            pow_hash = scrypt_pow(header)

            if pow_hash.startswith(target):
                break

            nonce += 1

        if not RUNNING:
            return None

        block_hash = double_sha256(
            header + pow_hash
        ).hex()

        block = Block(
            height=height,
            timestamp=payload["timestamp"],
            previous_hash=previous_hash,
            payload=payload,
            cythan=weave,
            nonce=nonce,
            pow_hash=pow_hash.hex(),
            block_hash=block_hash,
        )

        self.blocks.append(block)
        self.save()

        print("[BLOCK]      ", height)
        print("[NONCE]      ", nonce)
        print("[VECTOR]     ", weave["vector"])
        print("[BLAKE3]     ", weave["state"])
        print("[SHA256]     ", weave["sha256"])
        print("[SCRYPT]     ", weave["scrypt"])
        print("[COMMITMENT] ", weave["commitment"])
        print("[BLOCK HASH] ", block_hash)
        print(
            "[TIME]       ",
            f"{time.time() - started:.3f}s",
        )

        return block

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    def validate(self):

        if not self.blocks:
            return False

        for i, block in enumerate(self.blocks):

            expected_previous = (
                "00" * 32
                if i == 0
                else self.blocks[i - 1].block_hash
            )

            if block.previous_hash != expected_previous:
                return False

            if block.height != i:
                return False

        return True

    # --------------------------------------------------------
    # STORAGE
    # --------------------------------------------------------

    def save(self):

        data = {
            "network": NETWORK,
            "version": VERSION,
            "algorithm":
                "BLAKE3-DOUBLE-SHA256-SCRYPT",
            "blocks": [
                asdict(block)
                for block in self.blocks
            ],
        }

        temporary = CHAIN_FILE.with_suffix(".tmp")

        temporary.write_text(
            json.dumps(
                data,
                indent=2,
            )
        )

        temporary.replace(CHAIN_FILE)

    def load(self):

        data = json.loads(
            CHAIN_FILE.read_text()
        )

        if data.get("network") != NETWORK:
            raise RuntimeError(
                "network mismatch"
            )

        self.blocks = [
            Block(**block)
            for block in data["blocks"]
        ]


# ============================================================
# AUTOMATION
# ============================================================

def automate():

    print("=" * 70)
    print("             CYTHAN CODFISH MINER")
    print("=" * 70)

    print(
        "PIPELINE:"
        " BLAKE3 -> DOUBLE-SHA256 -> SCRYPT -> BLAKE3"
    )

    vector = blake3_256(
        b"CYTHAN|VECTOR|" +
        VECTOR_KEY
    )

    print("[VECTOR]", vector.hex())

    chain = CodfishChain()

    print(
        "[HEIGHT]",
        len(chain.blocks) - 1,
    )

    while RUNNING:

        chain.mine()

        if not chain.validate():
            raise RuntimeError(
                "CHAIN VALIDATION FAILED"
            )

        print("[VALID] chain verified")

        for _ in range(BLOCK_INTERVAL):

            if not RUNNING:
                break

            time.sleep(1)

    chain.save()

    print("[CODFISH] stopped safely")


# ============================================================
# SHUTDOWN
# ============================================================

def shutdown(signum, frame):

    global RUNNING

    print("\n[SHUTDOWN]")
    RUNNING = False


signal.signal(signal.SIGINT, shutdown)
signal.signal(signal.SIGTERM, shutdown)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    automate()