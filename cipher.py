"""Crypto utilities used by labs and the server.

Caesar:    text shift cipher, mirrors cipher.js for dashboard verification.
RSA-toy:   tiny-prime RSA, used by Lab 2. All math fits in regular ints.
QKD:       BB84 helpers - photon generation, basis matching, key extraction.
"""
import secrets
from math import gcd


# ---- Caesar ----------------------------------------------------------

def caesar_shift(text: str, key: int) -> str:
    k = ((key % 26) + 26) % 26
    out = []
    for ch in text:
        c = ord(ch)
        if 65 <= c <= 90:
            out.append(chr((c - 65 + k) % 26 + 65))
        elif 97 <= c <= 122:
            out.append(chr((c - 97 + k) % 26 + 97))
        else:
            out.append(ch)
    return "".join(out)


def caesar_encrypt(text, key): return caesar_shift(text, key)
def caesar_decrypt(text, key): return caesar_shift(text, -key)


# ---- Toy RSA ---------------------------------------------------------
# Real RSA uses ~2048-bit primes. We use primes ≤ 100 so:
#   (a) Kids can verify the math by hand
#   (b) Eve's "factor n" attack runs in milliseconds (the lesson)

SMALL_PRIMES = [p for p in [11, 13, 17, 19, 23, 29, 31, 37, 41, 43,
                            47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97]]


def _modinv(a, m):
    """Modular inverse via extended Euclidean."""
    g, x, _ = _egcd(a, m)
    if g != 1:
        raise ValueError(f"no modular inverse for {a} mod {m}")
    return x % m


def _egcd(a, b):
    if a == 0:
        return b, 0, 1
    g, x1, y1 = _egcd(b % a, a)
    return g, y1 - (b // a) * x1, x1


def rsa_generate_keypair():
    """Return (public, private) = ((n, e), (n, d)) plus (p, q) for explanation.
    Picks two distinct small primes randomly so each kid gets a unique key.
    """
    while True:
        p = secrets.choice(SMALL_PRIMES)
        q = secrets.choice(SMALL_PRIMES)
        if p == q:
            continue
        n = p * q
        if n < 128:
            # Need n bigger than any byte we'll encrypt (ASCII chars up to 127)
            continue
        phi = (p - 1) * (q - 1)
        # Pick e: small, coprime with phi. 7 works for almost everything; fall through to 5,3,11.
        for e in (7, 5, 3, 11, 13, 17, 19, 23):
            if gcd(e, phi) == 1 and e < phi:
                d = _modinv(e, phi)
                return {"n": n, "e": e}, {"n": n, "d": d}, {"p": p, "q": q, "phi": phi}
        # If none worked (unlucky prime pair), try a fresh pair.


def rsa_encrypt_char(m, pub):
    return pow(m, pub["e"], pub["n"])


def rsa_decrypt_char(c, priv):
    return pow(c, priv["d"], priv["n"])


def rsa_encrypt_text(text, pub):
    """Encrypt a string character by character. Returns list of ints."""
    return [rsa_encrypt_char(ord(ch), pub) for ch in text]


def rsa_decrypt_text(nums, priv):
    return "".join(chr(rsa_decrypt_char(c, priv)) for c in nums)


def rsa_factor(n):
    """Brute-force factor n. With n < 10000, this is essentially instant -
    which is the whole point of using toy primes."""
    for i in range(2, int(n ** 0.5) + 1):
        if n % i == 0:
            return i, n // i
    return None, None


# ---- BB84 (QKD) ------------------------------------------------------
# Photons represented as (bit, basis) where bit in {0,1}, basis in {'+', 'x'}.
# Measurement in matching basis returns the bit. Wrong basis returns random.

def bb84_alice_prepare(n_photons):
    """Alice picks n random bits and n random bases."""
    bits = [secrets.randbelow(2) for _ in range(n_photons)]
    bases = [secrets.choice(['+', 'x']) for _ in range(n_photons)]
    return bits, bases


def bb84_measure(photon_bit, photon_basis, measure_basis):
    """Measure a photon with a given basis. Matching basis = deterministic.
    Wrong basis = random result, AND the photon becomes set to that random value
    in the new basis (this is the physical key to why eavesdropping is detected)."""
    if photon_basis == measure_basis:
        return photon_bit, photon_bit, photon_basis  # measured value, post-photon bit, post-photon basis
    new_bit = secrets.randbelow(2)
    return new_bit, new_bit, measure_basis


def bb84_sift(alice_bases, bob_bases, alice_bits, bob_measurements):
    """Keep only positions where bases matched."""
    sifted_alice = []
    sifted_bob = []
    kept_positions = []
    for i, (ab, bb) in enumerate(zip(alice_bases, bob_bases)):
        if ab == bb:
            sifted_alice.append(alice_bits[i])
            sifted_bob.append(bob_measurements[i])
            kept_positions.append(i)
    return sifted_alice, sifted_bob, kept_positions


def bb84_check_intrusion(sifted_alice, sifted_bob, sample_size=None):
    """Compare a sample of sifted bits. Mismatches => Eve was probably listening.
    With no Eve: bits match perfectly. With Eve: ~25% mismatch in expectation."""
    if not sifted_alice:
        return 0.0, 0, 0
    if sample_size is None:
        # Compare all of them if sample size not specified (small key game)
        sample_size = len(sifted_alice)
    sample_size = min(sample_size, len(sifted_alice))
    mismatches = sum(1 for a, b in zip(sifted_alice[:sample_size], sifted_bob[:sample_size]) if a != b)
    rate = mismatches / sample_size
    return rate, mismatches, sample_size
